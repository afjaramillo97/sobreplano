"""SQLAlchemy models: catalog, prices, scraping, regulations, consents; Alembic owns the schema."""

import enum
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from geoalchemy2 import Geography, WKBElement, WKTElement
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sobreplano.domain.accounts import PromptReason, SignInMethod
from sobreplano.domain.alerts import AlertFrequency, PauseReason, Review, SendKind
from sobreplano.domain.catalog import HousingClass, Municipality, SaleStatus
from sobreplano.domain.changes import ChangeKind, HoldReason
from sobreplano.domain.consent import ConsentChannel, PurposeStatus, SubjectKind
from sobreplano.domain.events import EventKind, SiteEventKind
from sobreplano.domain.media import MediaKind
from sobreplano.domain.pricing import ObservationSource
from sobreplano.domain.regulations import DocumentKind, DocumentStatus
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.domain.subsidy import CajaOption, IncomeBracket

# Explicit names so migrations and `alembic check` agree on constraint names.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base carrying the naming convention."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class IdMixin:
    """UUID primary key; the domain generates it, so there is no server default."""

    id: Mapped[UUID] = mapped_column(primary_key=True)


class CreatedAtMixin:
    """Insert timestamp set by the database."""

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TimestampsMixin(CreatedAtMixin):
    """Insert and last-update timestamps; for mutable tables only."""

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    """Database values of an enum: the member values, not the member names."""
    return [str(member.value) for member in enum_cls]


def _str_enum(enum_cls: type[enum.StrEnum], name: str, length: int = 16) -> Enum:
    """A varchar column with a CHECK constraint over the enum values."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        # Without this SQLAlchemy does not emit the CHECK constraint.
        create_constraint=True,
        length=length,
        # Store "medellin", not the member name "MEDELLIN".
        values_callable=_enum_values,
    )


class DeveloperRow(IdMixin, TimestampsMixin, Base):
    """Row of `developers`."""

    __tablename__ = "developers"

    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    website_url: Mapped[str] = mapped_column(Text)
    # False takes the developer's media off the API at once, without deleting them (SPEC 14).
    media_allowed: Mapped[bool] = mapped_column(server_default=text("true"))


class ProjectRow(IdMixin, TimestampsMixin, Base):
    """Row of `projects`."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "whatsapp_number IS NULL OR whatsapp_number ~ '^[0-9]{10,15}$'",
            name="whatsapp_number_digits",
        ),
    )

    developer_id: Mapped[UUID] = mapped_column(ForeignKey("developers.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    municipality: Mapped[Municipality] = mapped_column(_str_enum(Municipality, "municipality"))
    neighborhood: Mapped[str | None] = mapped_column(Text)
    # Written as a WKT element and read back as WKB (see geo.py); geoalchemy2 adds the GIST index.
    # NULL while the developer publishes no map (SPEC 06); filled in when it appears.
    location: Mapped[WKBElement | WKTElement | None] = mapped_column(
        Geography(geometry_type="POINT", srid=4326)
    )
    source_url: Mapped[str] = mapped_column(Text)
    # What the page says today (SPEC 16): rewritten on every read, unlike the prices.
    sale_status: Mapped[SaleStatus] = mapped_column(
        _str_enum(SaleStatus, "sale_status"), server_default=text("'unknown'")
    )
    housing_class: Mapped[HousingClass] = mapped_column(
        _str_enum(HousingClass, "housing_class"), server_default=text("'unknown'")
    )
    last_listed_on: Mapped[date | None] = mapped_column(Date)
    whatsapp_number: Mapped[str | None] = mapped_column(Text)


class UnitTypeRow(IdMixin, TimestampsMixin, Base):
    """Row of `unit_types`."""

    __tablename__ = "unit_types"
    __table_args__ = (
        UniqueConstraint("project_id", "name"),
        CheckConstraint(
            "private_area_m2 IS NOT NULL OR built_area_m2 IS NOT NULL", name="area_present"
        ),
        CheckConstraint(
            "(private_area_m2 IS NULL OR private_area_m2 > 0)"
            " AND (built_area_m2 IS NULL OR built_area_m2 > 0)",
            name="area_positive",
        ),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    private_area_m2: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    built_area_m2: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    # Optional since migration 0002: some listings do not publish them.
    bedrooms: Mapped[int | None] = mapped_column(SmallInteger)
    bathrooms: Mapped[int | None] = mapped_column(SmallInteger)
    sold_on: Mapped[date | None] = mapped_column(Date)  # first day its page said "Vendido"


class PriceObservationRow(IdMixin, CreatedAtMixin, Base):
    """Row of `price_observations`; a database trigger makes it append-only (migration 0001)."""

    __tablename__ = "price_observations"
    __table_args__ = (
        UniqueConstraint("unit_type_id", "observed_on"),
        CheckConstraint("price_cop > 0", name="price_positive"),
    )

    unit_type_id: Mapped[UUID] = mapped_column(ForeignKey("unit_types.id"))
    price_cop: Mapped[int] = mapped_column(BigInteger)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_on: Mapped[date] = mapped_column(Date)
    source: Mapped[ObservationSource] = mapped_column(_str_enum(ObservationSource, "source"))
    source_url: Mapped[str] = mapped_column(Text)


class ProjectPriceObservationRow(IdMixin, CreatedAtMixin, Base):
    """Row of `project_price_observations`: a project's own "from" price on one day.

    Append-only by the same trigger function as price_observations (migration 0014).
    """

    __tablename__ = "project_price_observations"
    __table_args__ = (
        UniqueConstraint("project_id", "observed_on"),
        CheckConstraint("price_cop > 0", name="price_positive"),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    price_cop: Mapped[int] = mapped_column(BigInteger)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_on: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)


class CatalogSnapshotRow(CreatedAtMixin, Base):
    """Row of `catalog_snapshots`: the catalog's state on the day of a health report (SPEC 16)."""

    __tablename__ = "catalog_snapshots"

    taken_on: Mapped[date] = mapped_column(Date, primary_key=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)


class ScrapeRunRow(IdMixin, TimestampsMixin, Base):
    """Row of `scrape_runs`: one pass over one developer's site on one day."""

    __tablename__ = "scrape_runs"

    developer_id: Mapped[UUID] = mapped_column(ForeignKey("developers.id"))
    run_on: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[ScrapeRunStatus] = mapped_column(_str_enum(ScrapeRunStatus, "scrape_run_status"))
    pages_fetched: Mapped[int] = mapped_column(Integer, server_default="0")
    pages_failed: Mapped[int] = mapped_column(Integer, server_default="0")
    observations_recorded: Mapped[int] = mapped_column(Integer, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)


class ScrapedPageRow(IdMixin, CreatedAtMixin, Base):
    """Row of `scraped_pages`: one fetched page; `url` is the canonical URL, never /node/N."""

    __tablename__ = "scraped_pages"
    __table_args__ = (UniqueConstraint("scrape_run_id", "url"),)

    scrape_run_id: Mapped[UUID] = mapped_column(ForeignKey("scrape_runs.id"))
    url: Mapped[str] = mapped_column(Text)
    http_status: Mapped[int] = mapped_column(SmallInteger)
    content_sha256: Mapped[str] = mapped_column(CHAR(64))
    # NULL only on rows from before migration 0004; every new row has it.
    text_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    storage_key: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PageExtractionRow(IdMixin, CreatedAtMixin, Base):
    """Row of `page_extractions`: a validated LLM extraction, reused while the clean text holds."""

    __tablename__ = "page_extractions"
    # Model and prompt are part of the key: changing either re-extracts instead of mixing results.
    __table_args__ = (UniqueConstraint("text_sha256", "model", "prompt_version"),)

    text_sha256: Mapped[str] = mapped_column(CHAR(64))
    model: Mapped[str] = mapped_column(Text)
    # "legacy" on rows from before migration 0008.
    prompt_version: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)


class LlmUsageRow(IdMixin, CreatedAtMixin, Base):
    """Row of `llm_usage`: one LLM or embedding call with its tokens and cost (migration 0007)."""

    __tablename__ = "llm_usage"
    __table_args__ = (
        # "embedding": corpus and query embeddings (SPEC 15a, migration 0011).
        CheckConstraint("feature IN ('advisor', 'embedding')", name="feature_known"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_non_negative"),
        Index("ix_llm_usage_created_at", "created_at"),
    )

    feature: Mapped[str] = mapped_column(Text)
    # No foreign key: the usage record must outlive the conversation's deletion.
    thread_id: Mapped[UUID | None] = mapped_column()
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # NULL on rows from before migration 0008.
    prompt_version: Mapped[str | None] = mapped_column(Text)


class AdvisorThreadRow(IdMixin, CreatedAtMixin, Base):
    """Row of `advisor_threads`: message count and last activity; messages live in checkpoints."""

    __tablename__ = "advisor_threads"
    __table_args__ = (CheckConstraint("turns >= 0", name="turns_non_negative"),)

    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    turns: Mapped[int] = mapped_column(Integer, server_default="0")


class RateLimitHitRow(Base):
    """Row of `rate_limit_hits`: requests of one client in one window (migration 0009).

    client_key is a keyed hash of the IP, never the IP itself.
    """

    __tablename__ = "rate_limit_hits"
    __table_args__ = (
        CheckConstraint("window_kind IN ('minute', 'day')", name="window_kind_known"),
        CheckConstraint("hits > 0", name="hits_positive"),
    )

    bucket: Mapped[str] = mapped_column(Text, primary_key=True)
    window_kind: Mapped[str] = mapped_column(Text, primary_key=True)
    client_key: Mapped[str] = mapped_column(Text, primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    hits: Mapped[int] = mapped_column(Integer)


class ProjectEventsDailyRow(Base):
    """Row of `project_events_daily`: how many views or clicks a project had in a day (SPEC 16).

    A total and nothing else: no IP, user agent, referrer nor identifier.
    """

    __tablename__ = "project_events_daily"
    __table_args__ = (CheckConstraint("count > 0", name="count_positive"),)

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    kind: Mapped[EventKind] = mapped_column(_str_enum(EventKind, "event_kind"), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


def _one_of(values: type[enum.StrEnum]) -> str:
    return ", ".join(f"'{value}'" for value in values)


# The details each kind accepts: closed lists, so no free text can reach the table.
SITE_EVENT_DETAIL = (
    f"(kind IN ('auth_prompt', 'account_created') AND detail IN ({_one_of(PromptReason)}))"
    f" OR (kind = 'sign_in_method' AND detail IN ({_one_of(SignInMethod)}))"
)


class SiteEventsDailyRow(Base):
    """Row of `site_events_daily`: invitations shown and accounts opened in a day (SPEC 17a).

    A total and nothing else, as project_events_daily.
    """

    __tablename__ = "site_events_daily"
    __table_args__ = (
        CheckConstraint("count > 0", name="count_positive"),
        CheckConstraint(SITE_EVENT_DETAIL, name="detail_known"),
    )

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    kind: Mapped[SiteEventKind] = mapped_column(
        _str_enum(SiteEventKind, "site_event_kind"), primary_key=True
    )
    detail: Mapped[str] = mapped_column(Text, primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


# https only, except the fictitious catalog's local file server (SPEC 14, step 9).
_SAFE_URL = "(length({0}) <= 500 AND ({0} LIKE 'https://%' OR {0} LIKE 'http://127.0.0.1:4410/%'))"


class ProjectMediaRow(IdMixin, CreatedAtMixin, Base):
    """Row of `project_media`: a URL the browser loads from the developer, never a file.

    Not append-only: replaced on every read of the page, so what the developer took down
    stops showing. A floor plan or tour may belong to one of the project's unit types.
    """

    __tablename__ = "project_media"
    __table_args__ = (
        UniqueConstraint("project_id", "kind", "url"),
        UniqueConstraint("project_id", "kind", "position"),
        CheckConstraint(_SAFE_URL.format("url"), name="url_safe"),
        CheckConstraint(
            f"thumb_url IS NULL OR {_SAFE_URL.format('thumb_url')}", name="thumb_url_safe"
        ),
        CheckConstraint("position >= 0", name="position_not_negative"),
        CheckConstraint("width IS NULL OR width > 0", name="width_positive"),
        CheckConstraint("thumb_width IS NULL OR thumb_width > 0", name="thumb_width_positive"),
        CheckConstraint(
            "kind IN ('image', 'floor_plan')"
            " OR (thumb_url IS NULL AND width IS NULL AND thumb_width IS NULL)",
            name="sizes_only_for_images",
        ),
        CheckConstraint(
            "kind <> 'floor_plan' OR unit_type_id IS NOT NULL", name="floor_plan_has_unit_type"
        ),
        CheckConstraint(
            "kind IN ('floor_plan', 'tour') OR unit_type_id IS NULL",
            name="unit_type_only_for_plans_and_tours",
        ),
        # One floor plan and one tour per unit type.
        Index(
            "ux_project_media_unit_type",
            "unit_type_id",
            "kind",
            unique=True,
            postgresql_where=text("unit_type_id IS NOT NULL"),
        ),
    )

    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[MediaKind] = mapped_column(_str_enum(MediaKind, "media_kind"))
    unit_type_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("unit_types.id", ondelete="CASCADE")
    )
    url: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(SmallInteger)  # order within its kind; image 0 = cover
    thumb_url: Mapped[str | None] = mapped_column(Text)  # the developer's own small variant
    width: Mapped[int | None] = mapped_column(SmallInteger)
    thumb_width: Mapped[int | None] = mapped_column(SmallInteger)


EMBEDDING_DIMENSIONS = 1536  # text-embedding-3-small
# Same expression as migration 0011; unaccent is wrapped because it is not IMMUTABLE. The
# heading weighs more (A) than the text (B): ts_rank has no IDF, so without the weight a ficha
# that repeats "Decreto 1077" outranks the article whose heading is the number asked for.
PASSAGE_TSV = (
    "setweight(to_tsvector('spanish'::regconfig, extensions.immutable_unaccent(heading)), 'A')"
    " || setweight(to_tsvector('spanish'::regconfig, extensions.immutable_unaccent(text)), 'B')"
)


class LegalDocumentRow(IdMixin, TimestampsMixin, Base):
    """Row of `legal_documents`: an official norm or one of our fichas, without its text."""

    __tablename__ = "legal_documents"
    __table_args__ = (
        CheckConstraint("source_url LIKE 'https://%'", name="source_url_https"),
        CheckConstraint("review_by IS NULL OR review_by >= reviewed_on", name="review_after_read"),
    )

    slug: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[DocumentKind] = mapped_column(_str_enum(DocumentKind, "document_kind"))
    title: Mapped[str] = mapped_column(Text)
    number: Mapped[str | None] = mapped_column(Text)
    issuer: Mapped[str] = mapped_column(Text)
    issued_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[DocumentStatus] = mapped_column(_str_enum(DocumentStatus, "document_status"))
    source_url: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    retrieved_on: Mapped[date | None] = mapped_column(Date)
    reviewed_on: Mapped[date] = mapped_column(Date)
    review_by: Mapped[date | None] = mapped_column(Date)
    # Fichas only: the pages they cite, as [{"title", "url", "consulted_on"}].
    sources: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default=text("'[]'"))


class LegalPassageRow(IdMixin, TimestampsMixin, Base):
    """Row of `legal_passages`: one part of a version of an article, in force on a range of days.

    valid_to is exclusive and null while the version still rules; a new version closes the
    previous one, so rows are updated, not only inserted. A version longer than about 400
    tokens is stored in parts that share its heading, version and dates.
    """

    __tablename__ = "legal_passages"
    __table_args__ = (
        UniqueConstraint("document_id", "heading", "version", "part"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("part >= 1", name="part_positive"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_range"),
        CheckConstraint(
            "source_url IS NULL OR source_url LIKE 'https://%'", name="source_url_https"
        ),
        Index("ix_legal_passages_tsv", "tsv", postgresql_using="gin"),
    )

    document_id: Mapped[UUID] = mapped_column(ForeignKey("legal_documents.id", ondelete="CASCADE"))
    heading: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(SmallInteger)
    part: Mapped[int] = mapped_column(SmallInteger)
    text: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    amended_by: Mapped[str | None] = mapped_column(Text)
    # The amending norm the text was taken from, when it is not the document itself.
    source_url: Mapped[str | None] = mapped_column(Text)
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed(PASSAGE_TSV, persisted=True))
    embedding: Mapped[list[float]] = mapped_column(VECTOR(EMBEDDING_DIMENSIONS))
    embedding_model: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(CHAR(64))


class MinimumWageRow(TimestampsMixin, Base):
    """Row of `minimum_wages`: the SMMLV of a year and the decree that set it."""

    __tablename__ = "minimum_wages"
    __table_args__ = (
        CheckConstraint("year BETWEEN 2000 AND 2100", name="year_range"),
        CheckConstraint("amount_cop > 0", name="amount_positive"),
        CheckConstraint("source_url LIKE 'https://%'", name="source_url_https"),
    )

    year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    amount_cop: Mapped[int] = mapped_column(Integer)
    decree: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)


class AccountRow(TimestampsMixin, Base):
    """Row of `accounts`: the name of a person who finished signing up (SPEC 17a).

    user_id is a foreign key to auth.users with ON DELETE CASCADE, written by hand in migration
    0016: Alembic does not see Supabase's schema. The email is not copied here.
    """

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 40 AND display_name = btrim(display_name)",
            name="display_name_length",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(Text)


def _account_id(*, primary_key: bool = False, index: bool = False) -> Mapped[UUID]:
    """The key to the account a row belongs to: deleting the account deletes the row."""
    return mapped_column(
        ForeignKey("accounts.user_id", ondelete="CASCADE"), primary_key=primary_key, index=index
    )


class FollowedProjectRow(CreatedAtMixin, Base):
    """Row of `followed_projects`: a project an account follows (SPEC 17b)."""

    __tablename__ = "followed_projects"

    user_id: Mapped[UUID] = _account_id(primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id"), primary_key=True, index=True
    )


class SavedSearchRow(IdMixin, CreatedAtMixin, Base):
    """Row of `saved_searches`: a SearchCriteria with the name the person gave it."""

    __tablename__ = "saved_searches"
    __table_args__ = (
        CheckConstraint(
            "char_length(name) BETWEEN 1 AND 60 AND name = btrim(name)", name="name_length"
        ),
    )

    user_id: Mapped[UUID] = _account_id(index=True)
    name: Mapped[str] = mapped_column(Text)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB)


class SavedSearchMatchRow(CreatedAtMixin, Base):
    """Row of `saved_search_matches`: a project a search has found, told once at most."""

    __tablename__ = "saved_search_matches"

    search_id: Mapped[UUID] = mapped_column(
        ForeignKey("saved_searches.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id"), primary_key=True, index=True
    )
    known: Mapped[bool] = mapped_column(Boolean)  # it was there when the search was saved


class AlertPreferencesRow(TimestampsMixin, Base):
    """Row of `alert_preferences`: what an account wants to be told. Not the permission."""

    __tablename__ = "alert_preferences"

    user_id: Mapped[UUID] = _account_id(primary_key=True)
    projects: Mapped[bool] = mapped_column(Boolean)
    searches: Mapped[bool] = mapped_column(Boolean)
    subsidy: Mapped[bool] = mapped_column(Boolean)
    wage: Mapped[bool] = mapped_column(Boolean)
    frequency: Mapped[AlertFrequency] = mapped_column(_str_enum(AlertFrequency, "alert_frequency"))
    paused_reason: Mapped[PauseReason | None] = mapped_column(
        _str_enum(PauseReason, "pause_reason")
    )
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlertSendRow(IdMixin, CreatedAtMixin, Base):
    """Row of `alert_sends`: an email, stored before it is sent so it is never sent twice."""

    __tablename__ = "alert_sends"
    __table_args__ = (UniqueConstraint("user_id", "kind", "reference"),)

    user_id: Mapped[UUID] = _account_id()
    kind: Mapped[SendKind] = mapped_column(_str_enum(SendKind, "send_kind"))
    reference: Mapped[str] = mapped_column(Text)  # the day, or the news
    covers_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountProfileRow(TimestampsMixin, Base):
    """Row of `account_profiles`: the subsidy profile an account keeps, two codes (SPEC 17b)."""

    __tablename__ = "account_profiles"

    user_id: Mapped[UUID] = _account_id(primary_key=True)
    income_bracket: Mapped[IncomeBracket] = mapped_column(
        _str_enum(IncomeBracket, "profile_income_bracket")
    )
    caja: Mapped[CajaOption] = mapped_column(_str_enum(CajaOption, "profile_caja", length=24))


class AccountFinancesRow(TimestampsMixin, Base):
    """Row of `account_finances`: the calculator's simulation an account keeps (SPEC 17b)."""

    __tablename__ = "account_finances"
    __table_args__ = (
        CheckConstraint("income_cop > 0", name="income_positive"),
        CheckConstraint("savings_cop >= 0", name="savings_not_negative"),
        CheckConstraint("months_to_delivery BETWEEN 1 AND 60", name="months_range"),
        CheckConstraint("rate_ea_pct > 0 AND rate_ea_pct <= 40", name="rate_range"),
        CheckConstraint("years BETWEEN 5 AND 30", name="years_range"),
        CheckConstraint(
            "down_payment_pct >= 20 AND down_payment_pct < 100", name="down_payment_range"
        ),
    )

    user_id: Mapped[UUID] = _account_id(primary_key=True)
    income_cop: Mapped[int | None] = mapped_column(BigInteger)
    savings_cop: Mapped[int | None] = mapped_column(BigInteger)
    vis: Mapped[bool] = mapped_column(Boolean)
    months_to_delivery: Mapped[int | None] = mapped_column(SmallInteger)
    # No scale: what comes back must equal what the browser holds, or it would look changed.
    rate_ea_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    years: Mapped[int] = mapped_column(SmallInteger)
    down_payment_pct: Mapped[Decimal] = mapped_column(Numeric)


class AdvisorNoteRow(IdMixin, CreatedAtMixin, Base):
    """Row of `advisor_notes`: an answer of the advisor an account keeps, never the question."""

    __tablename__ = "advisor_notes"
    __table_args__ = (
        CheckConstraint("char_length(text) BETWEEN 1 AND 10000", name="text_length"),
        CheckConstraint("cardinality(projects) <= 6", name="projects_at_most"),
    )

    user_id: Mapped[UUID] = _account_id(index=True)
    text: Mapped[str] = mapped_column(Text)
    answered_on: Mapped[date] = mapped_column(Date)
    # Slugs, not keys: the note is what the answer said that day, not a relation of the catalog.
    projects: Mapped[list[str]] = mapped_column(ARRAY(Text))


class ProjectStateRow(TimestampsMixin, Base):
    """Row of `project_states`: the last photo of a project and what was told of it."""

    __tablename__ = "project_states"

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ProjectChangeRow(IdMixin, CreatedAtMixin, Base):
    """Row of `project_changes`. A trigger allows one update: the review of a held change."""

    __tablename__ = "project_changes"
    __table_args__ = (
        CheckConstraint(
            "(review IS NULL) = (reviewed_at IS NULL) AND (review IS NULL OR held IS NOT NULL)",
            name="review_only_if_held",
        ),
        UniqueConstraint(
            "project_id", "day", "kind", "unit_type_id", postgresql_nulls_not_distinct=True
        ),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[ChangeKind] = mapped_column(_str_enum(ChangeKind, "change_kind"))
    unit_type_id: Mapped[UUID | None] = mapped_column(ForeignKey("unit_types.id"), index=True)
    unit_name: Mapped[str | None] = mapped_column(Text)  # as it was that day
    area_m2: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    old_price_cop: Mapped[int | None] = mapped_column(BigInteger)
    new_price_cop: Mapped[int | None] = mapped_column(BigInteger)
    held: Mapped[HoldReason | None] = mapped_column(_str_enum(HoldReason, "hold_reason"))
    review: Mapped[Review | None] = mapped_column(_str_enum(Review, "review"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConsentPurposeRow(CreatedAtMixin, Base):
    """Row of `consent_purposes`: one version of a purpose and its notice hash per language."""

    __tablename__ = "consent_purposes"
    __table_args__ = (CheckConstraint("version >= 1", name="version_positive"),)

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    version: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    status: Mapped[PurposeStatus] = mapped_column(_str_enum(PurposeStatus, "purpose_status"))
    notice_hashes: Mapped[dict[str, str]] = mapped_column(JSONB)  # {"es": sha256, "en": ...}
    created_on: Mapped[date] = mapped_column(Date)


class ConsentEventRow(IdMixin, Base):
    """Row of `consent_events`: a permission given, refused or withdrawn. A trigger keeps it.

    No IP and no name: the subject is the random id the browser created (SPEC 15b).
    created_at is clock_timestamp(), not now(): two events in one transaction stay ordered.
    """

    __tablename__ = "consent_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["purpose_code", "purpose_version"],
            ["consent_purposes.code", "consent_purposes.version"],
            name="fk_consent_events_purpose_consent_purposes",
        ),
        CheckConstraint("NOT granted OR age_confirmed", name="granted_needs_age"),
        CheckConstraint("locale IN ('es', 'en')", name="locale_known"),
        CheckConstraint(
            "purpose_version >= 1 AND notice_version >= 1 AND policy_version >= 1",
            name="versions_positive",
        ),
        CheckConstraint("notice_hash ~ '^[0-9a-f]{64}$'", name="notice_hash_sha256"),
        # The server's question before each turn: the latest event of a subject and purpose.
        Index(
            "ix_consent_events_subject_purpose_created", "subject_ref", "purpose_code", "created_at"
        ),
        Index("ix_consent_events_purpose", "purpose_code", "purpose_version"),
    )

    subject_kind: Mapped[SubjectKind] = mapped_column(_str_enum(SubjectKind, "subject_kind"))
    subject_ref: Mapped[UUID] = mapped_column()
    purpose_code: Mapped[str] = mapped_column(Text)
    purpose_version: Mapped[int] = mapped_column(SmallInteger)
    granted: Mapped[bool] = mapped_column(Boolean)
    age_confirmed: Mapped[bool] = mapped_column(Boolean)
    notice_version: Mapped[int] = mapped_column(SmallInteger)
    notice_hash: Mapped[str] = mapped_column(CHAR(64))
    policy_version: Mapped[int] = mapped_column(SmallInteger)
    channel: Mapped[ConsentChannel] = mapped_column(_str_enum(ConsentChannel, "consent_channel"))
    locale: Mapped[str] = mapped_column(CHAR(2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SubsidyBracketRow(TimestampsMixin, Base):
    """Row of `subsidy_brackets`: an income range of the cajas' table and its subsidy.

    Loaded from corpus/manifest.yaml; document_slug and heading name the passage behind it.
    """

    __tablename__ = "subsidy_brackets"
    __table_args__ = (
        CheckConstraint("housing IN ('new')", name="housing_known"),
        CheckConstraint("bracket IN ('up_to_2', 'over_2_up_to_4')", name="bracket_with_row"),
        CheckConstraint(
            "min_income_smmlv >= 0 AND max_income_smmlv > min_income_smmlv", name="income_range"
        ),
        CheckConstraint("max_subsidy_smmlv > 0", name="subsidy_positive"),
        CheckConstraint(
            "max_price_share_pct > 0 AND max_price_share_pct <= 100", name="price_share_range"
        ),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_range"),
    )

    housing: Mapped[str] = mapped_column(Text, primary_key=True)
    bracket: Mapped[IncomeBracket] = mapped_column(
        _str_enum(IncomeBracket, "income_bracket"), primary_key=True
    )
    valid_from: Mapped[date] = mapped_column(Date, primary_key=True)
    valid_to: Mapped[date | None] = mapped_column(Date)
    min_income_smmlv: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_income_smmlv: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_subsidy_smmlv: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_price_share_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    document_slug: Mapped[str] = mapped_column(Text)
    heading: Mapped[str] = mapped_column(Text)
