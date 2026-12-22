"""Accounts: the account table, consent events of a user, and daily totals of the site.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-22 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
NEW_TABLES = ("accounts", "site_events_daily")
SITE_EVENT_KINDS = ("auth_prompt", "account_created", "sign_in_method")
SITE_EVENT_DETAIL = (
    "(kind IN ('auth_prompt', 'account_created')"
    " AND detail IN ('header', 'advisor_quota', 'advisor_budget'))"
    " OR (kind = 'sign_in_method' AND detail IN ('email', 'google'))"
)


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "accounts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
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
            "char_length(display_name) BETWEEN 1 AND 40 AND display_name = btrim(display_name)",
            name=op.f("ck_accounts_display_name_length"),
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_accounts")),
    )
    # By hand: auth.users belongs to Supabase Auth. Deleting the user deletes the account.
    op.execute(
        "ALTER TABLE accounts ADD CONSTRAINT fk_accounts_user_id_users "
        "FOREIGN KEY (user_id) REFERENCES auth.users (id) ON DELETE CASCADE"
    )
    op.create_table(
        "site_events_daily",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                *SITE_EVENT_KINDS,
                name=op.f("ck_site_events_daily_site_event_kind"),
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.CheckConstraint("count > 0", name=op.f("ck_site_events_daily_count_positive")),
        sa.CheckConstraint(SITE_EVENT_DETAIL, name=op.f("ck_site_events_daily_detail_known")),
        sa.PrimaryKeyConstraint("day", "kind", "detail", name=op.f("pk_site_events_daily")),
    )
    op.drop_constraint(op.f("ck_consent_events_subject_kind"), "consent_events", type_="check")
    op.create_check_constraint(
        op.f("ck_consent_events_subject_kind"), "consent_events", "subject_kind IN ('anon', 'user')"
    )
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {API_ROLES}")


def downgrade() -> None:
    """Revert this revision; it fails if an account already recorded a permission."""
    op.drop_constraint(op.f("ck_consent_events_subject_kind"), "consent_events", type_="check")
    op.create_check_constraint(
        op.f("ck_consent_events_subject_kind"), "consent_events", "subject_kind IN ('anon')"
    )
    op.drop_table("site_events_daily")
    op.drop_table("accounts")
