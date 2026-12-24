"""What an account keeps: simulation, subsidy profile and answers, with the notices it needs.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-24 17:00:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
NEW_TABLES = ("account_profiles", "account_finances", "advisor_notes")

# SHA-256 of the files in legal/notices/ after normalize_notice.
# tests/unit/test_legal_texts.py checks them against the files.
ACCOUNT_SYNC_V1_HASHES = {
    "es": "49140bcfbadeefcfdaf1dbcf4238e8dd5660e73e5f696deff2f106958eea80fb",
    "en": "3aaca4c8fc08ea5bac78123080caee434c9d47ff989d377390e1d58295c0469b",
}
ADVISOR_PROFILE_V2_HASHES = {
    "es": "a2f4e56ea248488fdcff14bf281dad6a217c8af8362be717210f2c2f54284cd9",
    "en": "7681da700addf88186d39fed2c27da69175938ca2742b1ac8b9b403261144812",
}
ALERTS_V2_HASHES = {
    "es": "010e3b339386ea6b045ec04560982e0ea67f126fac80462931381f9f14176d94",
    "en": "efbeb88007d536c8679f266563776b4f0b6be8e3c0a9f4c3231c87a7acf404b2",
}
SEEDS = (
    ("account_sync", 1, ACCOUNT_SYNC_V1_HASHES),
    ("advisor_profile", 2, ADVISOR_PROFILE_V2_HASHES),
    ("alerts", 2, ALERTS_V2_HASHES),
)

OLD_REASONS = "'header', 'advisor_quota', 'advisor_budget', 'follow', 'saved_search', 'topic'"
NEW_REASONS = f"{OLD_REASONS}, 'save_note', 'sync'"
SITE_EVENT_DETAIL = (
    "(kind IN ('auth_prompt', 'account_created') AND detail IN ({reasons}))"
    " OR (kind = 'sign_in_method' AND detail IN ('email', 'google'))"
)


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _account_key(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id"],
        ["accounts.user_id"],
        name=op.f(f"fk_{table}_user_id_accounts"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "account_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "income_bracket",
            sa.Enum(
                "up_to_2",
                "over_2_up_to_4",
                "over_4",
                "undisclosed",
                name="profile_income_bracket",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column(
            "caja",
            sa.Enum(
                "comfama",
                "comfenalco_antioquia",
                "other",
                "none",
                "undisclosed",
                name="profile_caja",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        _now("updated_at"),
        _now("created_at"),
        _account_key("account_profiles"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_account_profiles")),
    )

    op.create_table(
        "account_finances",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("income_cop", sa.BigInteger(), nullable=True),
        sa.Column("savings_cop", sa.BigInteger(), nullable=True),
        sa.Column("vis", sa.Boolean(), nullable=False),
        sa.Column("months_to_delivery", sa.SmallInteger(), nullable=True),
        sa.Column("rate_ea_pct", sa.Numeric(), nullable=True),
        sa.Column("years", sa.SmallInteger(), nullable=False),
        sa.Column("down_payment_pct", sa.Numeric(), nullable=False),
        _now("updated_at"),
        _now("created_at"),
        sa.CheckConstraint("income_cop > 0", name=op.f("ck_account_finances_income_positive")),
        sa.CheckConstraint(
            "savings_cop >= 0", name=op.f("ck_account_finances_savings_not_negative")
        ),
        sa.CheckConstraint(
            "months_to_delivery BETWEEN 1 AND 60", name=op.f("ck_account_finances_months_range")
        ),
        sa.CheckConstraint(
            "rate_ea_pct > 0 AND rate_ea_pct <= 40", name=op.f("ck_account_finances_rate_range")
        ),
        sa.CheckConstraint("years BETWEEN 5 AND 30", name=op.f("ck_account_finances_years_range")),
        sa.CheckConstraint(
            "down_payment_pct >= 20 AND down_payment_pct < 100",
            name=op.f("ck_account_finances_down_payment_range"),
        ),
        _account_key("account_finances"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_account_finances")),
    )

    op.create_table(
        "advisor_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("answered_on", sa.Date(), nullable=False),
        sa.Column("projects", postgresql.ARRAY(sa.Text()), nullable=False),
        _now("created_at"),
        sa.CheckConstraint(
            "char_length(text) BETWEEN 1 AND 10000", name=op.f("ck_advisor_notes_text_length")
        ),
        sa.CheckConstraint(
            "cardinality(projects) <= 6", name=op.f("ck_advisor_notes_projects_at_most")
        ),
        _account_key("advisor_notes"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_advisor_notes")),
    )
    op.create_index(op.f("ix_advisor_notes_user_id"), "advisor_notes", ["user_id"])

    _site_event_detail(NEW_REASONS)
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {API_ROLES}")

    # From here a yes to advisor_profile v1 no longer counts, and the site must show the v2:
    # migrate and merge back to back.
    op.execute(
        "UPDATE consent_purposes SET status = 'retired'"
        " WHERE code IN ('advisor_profile', 'alerts') AND version = 1"
    )
    for code, version, hashes in SEEDS:
        op.execute(
            sa.text(
                "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on) "
                "VALUES (:code, :version, 'active', CAST(:hashes AS jsonb), DATE '2026-12-24')"
            ).bindparams(code=code, version=version, hashes=json.dumps(hashes))
        )


def _site_event_detail(reasons: str) -> None:
    op.drop_constraint(
        op.f("ck_site_events_daily_detail_known"), "site_events_daily", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_site_events_daily_detail_known"),
        "site_events_daily",
        SITE_EVENT_DETAIL.format(reasons=reasons),
    )


def downgrade() -> None:
    """Revert this revision; it fails if one of its permissions was already recorded."""
    for code, version, _ in SEEDS:
        op.execute(
            sa.text(
                "DELETE FROM consent_purposes WHERE code = :code AND version = :version"
            ).bindparams(code=code, version=version)
        )
    op.execute(
        "UPDATE consent_purposes SET status = 'active'"
        " WHERE code IN ('advisor_profile', 'alerts') AND version = 1"
    )
    _site_event_detail(OLD_REASONS)
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
