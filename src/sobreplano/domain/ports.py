"""Ports: the repository interfaces that infrastructure implements."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from sobreplano.domain.account_data import AdvisorNote, Saved, Simulation
from sobreplano.domain.accounts import Account, AuthUser, Identity
from sobreplano.domain.advisor import AdvisorReply, AdvisorStep, LlmCall, TurnContext
from sobreplano.domain.alerts import (
    AlertPreferences,
    AlertRecipient,
    PauseReason,
    Review,
    SavedSearch,
    SendKind,
    StoredChange,
)
from sobreplano.domain.catalog import (
    Developer,
    GeoPoint,
    HousingClass,
    Project,
    SaleStatus,
    UnitType,
)
from sobreplano.domain.catalog_health import CatalogEntry, ProjectSnapshot
from sobreplano.domain.changes import Change, ProjectState
from sobreplano.domain.consent import ConsentEvent, ConsentPurpose, SubjectKind
from sobreplano.domain.developer_report import DeveloperReport, Month
from sobreplano.domain.events import EventKind, SiteEventKind, SiteTotals
from sobreplano.domain.listings import (
    DeveloperSummary,
    ProjectDetail,
    ProjectFilters,
    ProjectPage,
    ProjectSort,
)
from sobreplano.domain.mail import Email
from sobreplano.domain.media import ProjectMedia
from sobreplano.domain.pricing import PriceObservation, ProjectPriceObservation
from sobreplano.domain.rate_limit import ClientUsage, WindowCounts
from sobreplano.domain.regulations import (
    LegalDocument,
    MinimumWage,
    PassageKey,
    PassageValidity,
    PassageVersion,
    RetrievedPassage,
    SearchMode,
    StoredDocument,
)
from sobreplano.domain.scraping import (
    ExtractionResult,
    FetchedPage,
    ParsedProjectPage,
    ScrapedPage,
    ScrapeRun,
)
from sobreplano.domain.subsidy import BracketKey, SubsidyBracket, SubsidyProfile
from sobreplano.domain.watch import (
    Candidate,
    Classification,
    CorpusEntry,
    DocumentText,
    SourceResult,
    WageFinding,
    WatchItem,
    WatchMode,
    WatchRequest,
)
from sobreplano.domain.watch_state import RunState


class CatalogRepository(Protocol):
    """Storage for developers, projects and unit types. Does not commit."""

    def add_developer(self, developer: Developer) -> None: ...
    def get_developer_by_slug(self, slug: str) -> Developer | None: ...
    def add_project(self, project: Project) -> None: ...
    def get_project_by_slug(self, slug: str) -> Project | None: ...
    def get_project_by_source_url(self, url: str) -> Project | None: ...
    def update_project_location(self, project_id: UUID, location: GeoPoint) -> None: ...
    def update_project_source_url(self, project_id: UUID, url: str) -> None: ...
    # Sets last_listed_on for the developer's projects whose source_url is one of these.
    def mark_projects_listed(
        self, developer_id: UUID, source_urls: Sequence[str], day: date
    ) -> None: ...
    # What the page says today; it replaces what the last read stored.
    def update_project_page(
        self,
        project_id: UUID,
        *,
        sale_status: SaleStatus,
        housing_class: HousingClass,
        whatsapp_number: str | None,
        listed_on: date,
    ) -> None: ...
    def add_unit_type(self, unit_type: UnitType) -> None: ...
    def update_unit_type_sold_on(self, unit_type_id: UUID, sold_on: date | None) -> None: ...
    def update_unit_type_rooms(
        self, unit_type_id: UUID, *, bedrooms: int | None, bathrooms: int | None
    ) -> None: ...
    def list_unit_types(self, project_id: UUID) -> list[UnitType]: ...
    # Deletes the project's media and inserts these in the same transaction; returns how
    # many rows it deleted. Unit type media must carry their unit_type_id.
    def replace_project_media(self, project_id: UUID, media: Sequence[ProjectMedia]) -> int: ...


class PriceObservationRepository(Protocol):
    """Append-only storage for price observations: add and read, never update or delete."""

    def add(self, observation: PriceObservation) -> None: ...  # DuplicateObservationError
    def exists_for_day(self, unit_type_id: UUID, observed_on: date) -> bool: ...
    def list_by_unit_type(self, unit_type_id: UUID) -> list[PriceObservation]: ...


class ProjectPriceRepository(Protocol):
    """Append-only storage for projects' own "from" prices: add, never update or delete."""

    # False, and nothing stored, if the project already has one that observed_on day.
    def add(self, observation: ProjectPriceObservation) -> bool: ...


class MapLinkResolver(Protocol):
    """Finds the point behind a short map link, with one request and never an error."""

    def resolve(self, url: str) -> GeoPoint | None: ...


class ProjectListingQuery(Protocol):
    """Read-only queries: project listing, project detail with history, and developers."""

    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage: ...

    def get_project(self, slug: str) -> ProjectDetail | None: ...

    def list_developers(self) -> list[DeveloperSummary]: ...


class PageFetcher(Protocol):
    """Fetches one URL politely: project user-agent, robots.txt and a pause between requests."""

    def fetch(self, url: str) -> FetchedPage: ...  # FetchError
    def allows(self, url: str) -> bool: ...  # robots.txt check only; never requests url


class RawPageStore(Protocol):
    """Keeps raw HTML so a page can be re-extracted without visiting the site again."""

    def save(self, developer_slug: str, page: FetchedPage) -> str: ...  # returns the storage key


class ProjectPageExtractor(Protocol):
    """Reads a project and its unit types from the clean text of a page."""

    model: str  # "provider:model", the reuse key next to the clean-text hash
    prompt_version: str  # also part of the reuse key

    def extract(self, page_text: str) -> ExtractionResult: ...  # ExtractionError


class ScrapeRunRepository(Protocol):
    """Storage for scrape runs, their pages and reusable extractions. Does not commit."""

    def try_lock(self, developer_id: UUID) -> bool: ...  # held until the transaction ends
    def has_succeeded(self, developer_id: UUID, run_on: date) -> bool: ...
    def start(self, developer_id: UUID, run_on: date) -> ScrapeRun: ...
    def record_page(self, run_id: UUID, page: ScrapedPage) -> None: ...
    def find_extraction(
        self, text_sha256: str, model: str, prompt_version: str
    ) -> ExtractionResult | None: ...
    def save_extraction(self, text_sha256: str, result: ExtractionResult) -> None: ...
    def finish(self, run: ScrapeRun) -> None: ...


class DeveloperSite(Protocol):
    """One developer's website: where its listing is and how to read its project pages."""

    slug: str
    name: str
    website_url: str
    listing_url: str

    def project_urls(self, listing_html: str) -> list[str]:
        """Project page URLs from one listing page, already filtered by what it shows."""
        ...

    def next_listing_url(self, listing_html: str) -> str | None:
        """Absolute URL of the listing page after this one, or None on the last page."""
        ...

    def parse_project(self, page: FetchedPage) -> ParsedProjectPage | None:
        """Structured fields of a project page, or None if it is out of scope.

        Raises:
            PageParseError: if an in-scope page lacks its canonical URL or map link.
        """
        ...


class AdvisorAgent(Protocol):
    """Answers one user message inside a conversation that it remembers by thread_id."""

    def reply(
        self,
        thread_id: UUID,
        message: str,
        on_step: Callable[[AdvisorStep], None] | None = None,
        context: TurnContext | None = None,
    ) -> AdvisorReply:
        """Answer message within the conversation thread_id.

        on_step, if given, is told when each tool starts and ends; it may be called from
        another thread, and an error it raises does not stop the turn. context, if given,
        is known only for this turn and never stored in the conversation.

        Raises:
            AdvisorUnavailableError: if the model cannot be reached.
            AdvisorLimitError: if the message needs more tool rounds than allowed.
        """
        ...


class LlmUsageRepository(Protocol):
    """Append-only log of LLM calls with their tokens and cost. Does not commit."""

    def add(self, feature: str, call: LlmCall, thread_id: UUID | None) -> None: ...
    def cost_on(self, feature: str, day: date) -> Decimal: ...  # day in America/Bogota


class AdvisorThreadRepository(Protocol):
    """Advisor conversations: message count and last activity, never the messages."""

    def create(self) -> UUID: ...
    def get_turns(self, thread_id: UUID) -> int | None: ...  # None if it does not exist
    def record_turn(self, thread_id: UUID) -> None: ...  # turns + 1, last_message_at = now()
    def list_inactive_since(self, cutoff: datetime) -> list[UUID]: ...
    def delete(self, thread_id: UUID) -> None: ...


class RateLimitRepository(Protocol):
    """Request counters per group of routes, client and window. Commits on its own.

    Every method raises RateLimitStoreError if the counters cannot be reached.
    """

    def hit(
        self, bucket: str, client_key: str, minute_start: datetime, day_start: datetime
    ) -> WindowCounts:
        """Count one request in both windows and return the counts with it included."""
        ...

    def prune(self, before: datetime) -> int:
        """Delete windows that started before `before`; returns how many."""
        ...

    def refund_day(self, bucket: str, client_key: str, day_start: datetime) -> None: ...
    def days_of(self, bucket: str, client_key: str) -> dict[datetime, int]: ...  # by day start
    def forget(self, bucket: str, client_key: str) -> None: ...  # every window of a client
    def usage_since(self, since: datetime) -> list[ClientUsage]:
        """Each client's usage per group in the windows started at or after since."""
        ...


@dataclass(frozen=True)
class EmbeddingBatch:
    """Vectors for a list of texts, in the same order, and the call that made them."""

    vectors: list[list[float]]
    call: LlmCall


class Embedder(Protocol):
    """Turns texts into vectors with one model (SPEC 15a)."""

    @property
    def model(self) -> str: ...  # "provider:model", stored next to every vector
    def embed(self, texts: Sequence[str]) -> EmbeddingBatch: ...  # EmbeddingError


class RegulationCatalog(Protocol):
    """Read-only list of the corpus documents, without their text (GET /regulations), and of
    the minimum wages (GET /minimum-wages)."""

    def list_documents(self) -> list[LegalDocument]: ...
    def list_wages(self) -> list[MinimumWage]: ...  # oldest year first
    # By document slug, each article's versions by heading then version (SPEC 15c).
    def list_validity(self) -> dict[str, list[PassageValidity]]: ...


class RegulationRetrieval(Protocol):
    """Passages of the regulations corpus for a question on a date, best first (SPEC 15a)."""

    def retrieve(
        self, query: str, as_of: date, mode: SearchMode = SearchMode.HYBRID
    ) -> list[RetrievedPassage]: ...  # EmbeddingError, RegulationSearchError


class MinimumWageQuery(Protocol):
    """The SMMLV of a year, as loaded in minimum_wages (SPEC 15a)."""

    def get_wage(self, year: int) -> MinimumWage | None: ...


class RegulationCorpusRepository(Protocol):
    """Storage for the regulations corpus and the minimum wages. Flushes, never commits."""

    def stored_documents(self) -> dict[str, StoredDocument]: ...  # by slug
    def stored_wages(self) -> dict[int, MinimumWage]: ...  # by year
    def save_document(
        self, document: LegalDocument, source_sha256: str | None, retrieved_on: date | None
    ) -> None: ...  # insert or update by slug
    def delete_document(self, slug: str) -> None: ...  # with its passages
    def save_passage(
        self,
        document_slug: str,
        passage: PassageVersion,
        text_sha256: str,
        embedding: list[float] | None,  # None keeps the stored vector: only dates changed
        embedding_model: str,
    ) -> None: ...  # insert or update by (document, heading, version, part)
    def delete_passage(self, document_slug: str, key: PassageKey) -> None: ...
    def save_wage(self, wage: MinimumWage) -> None: ...  # insert or update by year
    def stored_brackets(self) -> dict[BracketKey, SubsidyBracket]: ...
    def save_bracket(self, bracket: SubsidyBracket) -> None: ...  # insert or update by key
    def delete_bracket(self, key: BracketKey) -> None: ...


class ConsentRepository(Protocol):
    """Consent purposes and the append-only consent events (SPEC 15b). Flushes, never commits."""

    def active_purpose(self, code: str) -> ConsentPurpose | None: ...  # the active version
    def add(self, event: ConsentEvent) -> ConsentEvent: ...  # with id and created_at set
    def latest(
        self, subject_kind: SubjectKind, subject_ref: UUID, purpose_code: str
    ) -> ConsentEvent | None: ...
    def events_of(
        self, subject_kind: SubjectKind, subject_ref: UUID
    ) -> list[ConsentEvent]: ...  # oldest first


class ProjectEventRepository(Protocol):
    """Daily totals of views and clicks per project (SPEC 16). Flushes, never commits."""

    def count(self, slug: str, kind: EventKind, day: date) -> bool: ...  # False: no such project


class SiteEventRepository(Protocol):
    """Daily totals of the site as a whole (SPEC 17a). Flushes, never commits."""

    def count(self, kind: SiteEventKind, detail: str, day: date) -> None: ...
    def totals(self, since: date, until: date) -> SiteTotals: ...  # both days included


class TokenVerifier(Protocol):
    """Checks the access tokens of Supabase Auth (SPEC 17a)."""

    def verify(self, token: str) -> Identity: ...  # InvalidTokenError, IdentityUnavailableError


class AccountRepository(Protocol):
    """Accounts and the users of Supabase Auth behind them (SPEC 17a). Flushes, never commits."""

    def user(self, user_id: UUID) -> AuthUser | None: ...  # None once deleted
    def get(self, user_id: UUID) -> Account | None: ...  # None before the last screen
    def add(self, user_id: UUID, display_name: str) -> bool: ...  # False: it already existed
    def rename(self, user_id: UUID, display_name: str) -> Account | None: ...
    def drop_other_access(self, user_id: UUID, keep_session: UUID | None) -> None: ...
    def stored_identity(self, user_id: UUID) -> dict[str, Any]: ...  # for the download
    def stored_data(self, user_id: UUID) -> dict[str, list[dict[str, Any]]]: ...  # by table
    def delete(self, user_id: UUID) -> None: ...  # the user, with everything that hangs from it
    def delete_unfinished(self, before: datetime) -> int: ...  # users without an account


class FollowRepository(Protocol):
    """The projects an account follows (SPEC 17b). Flushes, never commits."""

    def follow(self, user_id: UUID, slug: str) -> bool: ...  # False: no such project
    def unfollow(self, user_id: UUID, slug: str) -> None: ...  # nothing if not followed
    def followed(self, user_id: UUID) -> dict[UUID, datetime]: ...  # project id: since when
    def slugs(self, project_ids: Sequence[UUID]) -> dict[UUID, str]: ...


class AccountDataRepository(Protocol):
    """What an account keeps (SPEC 17b, part B). Flushes, never commits; checks no permission."""

    def lock(self, user_id: UUID) -> None: ...  # one request of the account at a time
    def simulation(self, user_id: UUID) -> Saved[Simulation] | None: ...
    def save_simulation(self, user_id: UUID, simulation: Simulation) -> Saved[Simulation]: ...
    def delete_simulation(self, user_id: UUID) -> None: ...  # nothing if there was none
    def profile(self, user_id: UUID) -> Saved[SubsidyProfile] | None: ...
    def save_profile(self, user_id: UUID, profile: SubsidyProfile) -> Saved[SubsidyProfile]: ...
    def delete_profile(self, user_id: UUID) -> None: ...
    def notes(self, user_id: UUID) -> list[AdvisorNote]: ...  # the last one first
    def add_note(self, note: AdvisorNote) -> AdvisorNote: ...  # AccountLimitError
    def delete_note(self, user_id: UUID, note_id: UUID) -> bool: ...  # False: not theirs


class SavedSearchRepository(Protocol):
    """The searches of an account and the projects each has found. Flushes, never commits."""

    def add(self, search: SavedSearch, known: Sequence[UUID]) -> SavedSearch: ...
    def delete(self, user_id: UUID, search_id: UUID) -> bool: ...  # False: not theirs
    def of(self, user_id: UUID) -> list[SavedSearch]: ...  # newest first
    def every(self) -> list[SavedSearch]: ...  # of every account, for the detector
    def matches(self) -> dict[UUID, dict[UUID, bool]]: ...  # search: project: known when saved
    def forget_known(self, search_id: UUID, project_id: UUID) -> None: ...
    def add_match(self, search_id: UUID, project_id: UUID) -> None: ...
    def found_since(self, user_id: UUID, since: datetime) -> list[tuple[UUID, UUID]]: ...
    def latest_found(self, user_id: UUID) -> dict[UUID, tuple[str, datetime]]: ...  # slug, when


class AlertPreferencesRepository(Protocol):
    """What each account wants to be told. Flushes, never commits."""

    def get(self, user_id: UUID) -> AlertPreferences | None: ...  # None: it never chose
    def save(self, user_id: UUID, preferences: AlertPreferences) -> None: ...  # upsert
    def pause(self, email: str, reason: PauseReason) -> bool: ...  # False: no such account


class AlertRecipientQuery(Protocol):
    """The accounts with the permission in force and their emails not paused."""

    def recipients(self) -> list[AlertRecipient]: ...


class CatalogChangeRepository(Protocol):
    """The photos of the catalog and what changed between them. Flushes, never commits."""

    def photos(self) -> dict[UUID, ProjectState]: ...
    def save_photos(self, states: Sequence[ProjectState]) -> None: ...  # upsert
    def add(self, changes: Sequence[Change]) -> None: ...
    def held(self) -> list[StoredChange]: ...  # not reviewed yet, oldest first
    def review(self, change_id: UUID, review: Review) -> None: ...
    def available_since(self, since: datetime) -> list[StoredChange]: ...  # for the emails
    def latest(self, project_ids: Sequence[UUID]) -> dict[UUID, StoredChange]: ...


class AlertSendRepository(Protocol):
    """The emails already claimed. The row is committed before the email leaves."""

    def claim(
        self, user_id: UUID, kind: SendKind, reference: str, covers_until: datetime
    ) -> bool: ...  # False: it was already claimed
    def covered_until(self, user_id: UUID) -> datetime | None: ...  # of its last changes email
    def claimed(self, kind: SendKind, reference: str) -> set[UUID]: ...  # who already got it
    def emailed_since(self, moment: datetime) -> set[UUID]: ...  # any kind of email


class SubsidyBracketQuery(Protocol):
    """The caja subsidy brackets for new housing in force on a day, and the norm behind them
    (SPEC 15b)."""

    def brackets_on(self, day: date) -> list[SubsidyBracket]: ...  # lowest income first
    def get_document(self, slug: str) -> LegalDocument | None: ...


class WatchSource(Protocol):
    """A source the corpus watch reads (SPEC 15c): a list of norms, a page, a search."""

    @property
    def name(self) -> str: ...  # stable: it keys the source's state and failures
    def runs_in(self, modes: frozenset[WatchMode]) -> bool: ...
    def collect(self, request: WatchRequest) -> SourceResult: ...  # WatchSourceError


class Classifier(Protocol):
    """Reads a watched item against the corpus index and says whether it matters (SPEC 15c)."""

    @property
    def model(self) -> str: ...  # "provider:model"
    def classify(
        self, item: WatchItem, corpus: Sequence[CorpusEntry]
    ) -> Classification: ...  # ClassificationError


class WatchState(Protocol):
    """Where the corpus watch keeps its RunState between runs (state.json, SPEC 15c)."""

    def load(self) -> RunState: ...  # an empty RunState the first time
    def save(self, state: RunState) -> None: ...


class WatchActions(Protocol):
    """What the corpus watch does with what it found: issues (and, for the wage, a PR)."""

    def known_keys(self) -> set[str]: ...  # watch keys of issues and PRs, open or closed
    def open_issue(self, candidate: Candidate) -> str: ...  # its URL
    def source_down(self, source: str, reason: str) -> str: ...  # its URL
    def propose_wage(self, finding: WageFinding) -> str: ...  # the PR's URL; never merges


class DocumentReader(Protocol):
    """Reads the PDF a watched item links to, under the fetcher's rules (SPEC 15c)."""

    def read(self, item: WatchItem) -> DocumentText | None: ...  # None: no PDF; WatchSourceError


class WageFinder(Protocol):
    """Finds the decree that sets a year's minimum wage and reads its amount twice."""

    def find(
        self, year: int, items: Sequence[WatchItem], request: WatchRequest
    ) -> list[WageFinding]: ...  # WatchSourceError if it cannot search at all


class Mailer(Protocol):
    """Sends an email to whom it names, or to the owner if it names nobody."""

    def send(self, email: Email) -> None: ...  # MailError


class DeveloperReportSource(Protocol):
    """What the monthly report says of each developer (SPEC 16)."""

    def reports(self, month: Month) -> list[DeveloperReport]: ...  # every developer, by name


class ReportStore(Protocol):
    """Keeps the monthly reports. A repeated key replaces the file."""

    def save(self, key: str, content: str, media_type: str) -> str: ...  # where it is


class CatalogHealthSource(Protocol):
    """The catalog as the weekly health report reads it (SPEC 16)."""

    def entries(self) -> list[CatalogEntry]: ...  # every housing project, in any status
    def run_days(self) -> dict[str, list[date]]: ...  # succeeded runs, by developer slug


class CatalogSnapshotRepository(Protocol):
    """One snapshot of the catalog per report, to tell what changed since the last one."""

    def latest_before(self, day: date) -> tuple[date, dict[str, ProjectSnapshot]] | None: ...
    def save(self, day: date, snapshot: Mapping[str, ProjectSnapshot]) -> None: ...  # upsert
