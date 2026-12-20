"""Consents and caja subsidy brackets: purposes, append-only consent events, subsidy brackets.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-20 00:27:24.568424
"""

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
NEW_TABLES = ("consent_purposes", "consent_events", "subsidy_brackets")
# SHA-256 of legal/notices/advisor_profile/v1.{es,en}.md after normalize_notice. A published
# notice never changes: tests/unit/infrastructure/test_legal_texts.py checks these hashes.
ADVISOR_PROFILE_V1_HASHES = {
    "es": "e2820ffcc8607470f288c2f1173bf0453462d60df128e2e988c18adefa8874d5",
    "en": "552e2cbd7e1006906640d6c327949ebf9b9d8b1787af359550dd34b04d2c8794",
}


def upgrade() -> None:
    """Apply this revision.

    consent_events is the proof of each permission: a trigger refuses UPDATE, DELETE and
    TRUNCATE unless the session sets sobreplano.consent_purge to 'on', which only the retention
    purge will do once the lawyer sets the period (SPEC 15b).
    """
    op.create_table(
        "consent_purposes",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("version", sa.SmallInteger(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "retired",
                name="purpose_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("notice_hashes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_on", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_consent_purposes_version_positive")),
        sa.PrimaryKeyConstraint("code", "version", name=op.f("pk_consent_purposes")),
    )
    op.create_table(
        "subsidy_brackets",
        sa.Column("housing", sa.Text(), nullable=False),
        sa.Column(
            "bracket",
            sa.Enum(
                "up_to_2",
                "over_2_up_to_4",
                "over_4",
                "undisclosed",
                name="income_bracket",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("min_income_smmlv", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("max_income_smmlv", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("max_subsidy_smmlv", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("max_price_share_pct", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("document_slug", sa.Text(), nullable=False),
        sa.Column("heading", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "bracket IN ('up_to_2', 'over_2_up_to_4')",
            name=op.f("ck_subsidy_brackets_bracket_with_row"),
        ),
        sa.CheckConstraint("housing IN ('new')", name=op.f("ck_subsidy_brackets_housing_known")),
        sa.CheckConstraint(
            "max_price_share_pct > 0 AND max_price_share_pct <= 100",
            name=op.f("ck_subsidy_brackets_price_share_range"),
        ),
        sa.CheckConstraint(
            "max_subsidy_smmlv > 0", name=op.f("ck_subsidy_brackets_subsidy_positive")
        ),
        sa.CheckConstraint(
            "min_income_smmlv >= 0 AND max_income_smmlv > min_income_smmlv",
            name=op.f("ck_subsidy_brackets_income_range"),
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name=op.f("ck_subsidy_brackets_valid_range"),
        ),
        sa.PrimaryKeyConstraint(
            "housing", "bracket", "valid_from", name=op.f("pk_subsidy_brackets")
        ),
    )
    op.create_table(
        "consent_events",
        sa.Column(
            "subject_kind",
            sa.Enum(
                "anon", name="subject_kind", native_enum=False, create_constraint=True, length=16
            ),
            nullable=False,
        ),
        sa.Column("subject_ref", sa.Uuid(), nullable=False),
        sa.Column("purpose_code", sa.Text(), nullable=False),
        sa.Column("purpose_version", sa.SmallInteger(), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("age_confirmed", sa.Boolean(), nullable=False),
        sa.Column("notice_version", sa.SmallInteger(), nullable=False),
        sa.Column("notice_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("policy_version", sa.SmallInteger(), nullable=False),
        sa.Column(
            "channel",
            sa.Enum(
                "web",
                "email",
                name="consent_channel",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("locale", sa.CHAR(length=2), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint("locale IN ('es', 'en')", name=op.f("ck_consent_events_locale_known")),
        sa.CheckConstraint(
            "notice_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_consent_events_notice_hash_sha256")
        ),
        sa.CheckConstraint(
            "NOT granted OR age_confirmed", name=op.f("ck_consent_events_granted_needs_age")
        ),
        sa.CheckConstraint(
            "purpose_version >= 1 AND notice_version >= 1 AND policy_version >= 1",
            name=op.f("ck_consent_events_versions_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["purpose_code", "purpose_version"],
            ["consent_purposes.code", "consent_purposes.version"],
            name="fk_consent_events_purpose_consent_purposes",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consent_events")),
    )
    op.create_index(
        "ix_consent_events_purpose",
        "consent_events",
        ["purpose_code", "purpose_version"],
        unique=False,
    )
    op.create_index(
        "ix_consent_events_subject_purpose_created",
        "consent_events",
        ["subject_ref", "purpose_code", "created_at"],
        unique=False,
    )
    op.execute(
        """
        CREATE FUNCTION prevent_consent_event_changes() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            IF coalesce(current_setting('sobreplano.consent_purge', true), '') = 'on' THEN
                RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
            END IF;
            RAISE EXCEPTION 'consent_events is append-only: % refused', TG_OP
                USING ERRCODE = 'restrict_violation';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER consent_events_no_update_delete
        BEFORE UPDATE OR DELETE ON consent_events
        FOR EACH ROW EXECUTE FUNCTION prevent_consent_event_changes()
        """
    )
    op.execute(
        """
        CREATE TRIGGER consent_events_no_truncate
        BEFORE TRUNCATE ON consent_events
        FOR EACH STATEMENT EXECUTE FUNCTION prevent_consent_event_changes()
        """
    )
    purposes = sa.table(
        "consent_purposes",
        sa.column("code", sa.Text()),
        sa.column("version", sa.SmallInteger()),
        sa.column("status", sa.Text()),
        sa.column("notice_hashes", postgresql.JSONB()),
        sa.column("created_on", sa.Date()),
    )
    op.bulk_insert(
        purposes,
        [
            {
                "code": "advisor_profile",
                "version": 1,
                "status": "active",
                "notice_hashes": ADVISOR_PROFILE_V1_HASHES,
                "created_on": date(2026, 12, 20),
            }
        ],
    )
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {API_ROLES}")


def downgrade() -> None:
    """Revert this revision: the consent events go with it."""
    op.execute("DROP TRIGGER consent_events_no_truncate ON consent_events")
    op.execute("DROP TRIGGER consent_events_no_update_delete ON consent_events")
    op.execute("DROP FUNCTION prevent_consent_event_changes()")
    op.drop_index("ix_consent_events_subject_purpose_created", table_name="consent_events")
    op.drop_index("ix_consent_events_purpose", table_name="consent_events")
    op.drop_table("consent_events")
    op.drop_table("subsidy_brackets")
    op.drop_table("consent_purposes")
