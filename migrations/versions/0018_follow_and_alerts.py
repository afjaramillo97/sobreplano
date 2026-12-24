"""Follow and alerts: what an account follows, what changed in the catalog, and what was sent.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-24 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
NEW_TABLES = (
    "followed_projects",
    "saved_searches",
    "saved_search_matches",
    "alert_preferences",
    "alert_sends",
    "project_states",
    "project_changes",
)
CHANGE_KINDS = (
    "price_down",
    "price_up",
    "first_price",
    "new_unit",
    "unit_sold",
    "on_sale",
    "sold_out",
    "withdrawn",
    "back",
)
OLD_REASONS = "'header', 'advisor_quota', 'advisor_budget'"
NEW_REASONS = f"{OLD_REASONS}, 'follow', 'saved_search', 'topic'"
SITE_EVENT_DETAIL = (
    "(kind IN ('auth_prompt', 'account_created') AND detail IN ({reasons}))"
    " OR (kind = 'sign_in_method' AND detail IN ('email', 'google'))"
)


def _enum(name: str, values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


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


def _project_key(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["project_id"], ["projects.id"], name=op.f(f"fk_{table}_project_id_projects")
    )


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "followed_projects",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        _now("created_at"),
        _account_key("followed_projects"),
        _project_key("followed_projects"),
        sa.PrimaryKeyConstraint("user_id", "project_id", name=op.f("pk_followed_projects")),
    )
    op.create_index(op.f("ix_followed_projects_project_id"), "followed_projects", ["project_id"])

    op.create_table(
        "saved_searches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _now("created_at"),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 60 AND name = btrim(name)",
            name=op.f("ck_saved_searches_name_length"),
        ),
        _account_key("saved_searches"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_searches")),
    )
    op.create_index(op.f("ix_saved_searches_user_id"), "saved_searches", ["user_id"])

    op.create_table(
        "saved_search_matches",
        sa.Column("search_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("known", sa.Boolean(), nullable=False),
        _now("created_at"),
        sa.ForeignKeyConstraint(
            ["search_id"],
            ["saved_searches.id"],
            name=op.f("fk_saved_search_matches_search_id_saved_searches"),
            ondelete="CASCADE",
        ),
        _project_key("saved_search_matches"),
        sa.PrimaryKeyConstraint("search_id", "project_id", name=op.f("pk_saved_search_matches")),
    )
    op.create_index(
        op.f("ix_saved_search_matches_project_id"), "saved_search_matches", ["project_id"]
    )

    op.create_table(
        "alert_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("projects", sa.Boolean(), nullable=False),
        sa.Column("searches", sa.Boolean(), nullable=False),
        sa.Column("subsidy", sa.Boolean(), nullable=False),
        sa.Column("wage", sa.Boolean(), nullable=False),
        sa.Column("frequency", _enum("alert_frequency", ("daily", "weekly")), nullable=False),
        sa.Column("paused_reason", _enum("pause_reason", ("bounce", "complaint")), nullable=True),
        sa.Column("resumed_at", sa.DateTime(timezone=True), nullable=True),
        _now("updated_at"),
        _now("created_at"),
        _account_key("alert_preferences"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_alert_preferences")),
    )

    op.create_table(
        "alert_sends",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", _enum("send_kind", ("changes", "news")), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("covers_until", sa.DateTime(timezone=True), nullable=False),
        _now("created_at"),
        _account_key("alert_sends"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert_sends")),
        # What stops a second email; also the index of the user_id key.
        sa.UniqueConstraint(
            "user_id", "kind", "reference", name=op.f("uq_alert_sends_user_id_kind_reference")
        ),
    )

    op.create_table(
        "project_states",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _now("updated_at"),
        _now("created_at"),
        _project_key("project_states"),
        sa.PrimaryKeyConstraint("project_id", name=op.f("pk_project_states")),
    )

    op.create_table(
        "project_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", _enum("change_kind", CHANGE_KINDS), nullable=False),
        sa.Column("unit_type_id", sa.Uuid(), nullable=True),
        sa.Column("unit_name", sa.Text(), nullable=True),
        sa.Column("area_m2", sa.Numeric(precision=7, scale=2), nullable=True),
        sa.Column("old_price_cop", sa.BigInteger(), nullable=True),
        sa.Column("new_price_cop", sa.BigInteger(), nullable=True),
        sa.Column(
            "held",
            _enum("hold_reason", ("big_move", "many_repriced", "many_leaving")),
            nullable=True,
        ),
        sa.Column("review", _enum("review", ("released", "discarded")), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        _now("created_at"),
        sa.CheckConstraint(
            "(review IS NULL) = (reviewed_at IS NULL) AND (review IS NULL OR held IS NOT NULL)",
            name=op.f("ck_project_changes_review_only_if_held"),
        ),
        _project_key("project_changes"),
        sa.ForeignKeyConstraint(
            ["unit_type_id"],
            ["unit_types.id"],
            name=op.f("fk_project_changes_unit_type_id_unit_types"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_changes")),
        # NULLS NOT DISTINCT: a change of the project itself has no unit type.
        sa.UniqueConstraint(
            "project_id",
            "day",
            "kind",
            "unit_type_id",
            name=op.f("uq_project_changes_project_id_day_kind_unit_type_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(op.f("ix_project_changes_unit_type_id"), "project_changes", ["unit_type_id"])
    # Insert only, except the owner's one decision about a held change.
    op.execute(
        """
        CREATE FUNCTION guard_project_changes() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.held IS NOT NULL AND OLD.review IS NULL AND NEW.review IS NOT NULL
                    AND to_jsonb(NEW) - 'review' - 'reviewed_at'
                        = to_jsonb(OLD) - 'review' - 'reviewed_at'
                THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'project_changes is append-only';
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER project_changes_no_update_delete
        BEFORE UPDATE OR DELETE ON project_changes
        FOR EACH ROW EXECUTE FUNCTION guard_project_changes()
        """
    )
    op.execute(
        """
        CREATE TRIGGER project_changes_no_truncate
        BEFORE TRUNCATE ON project_changes
        FOR EACH STATEMENT EXECUTE FUNCTION guard_project_changes()
        """
    )

    _site_event_detail(NEW_REASONS)
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {API_ROLES}")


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
    """Revert this revision; it fails if an invitation of the new reasons was already counted."""
    _site_event_detail(OLD_REASONS)
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_project_changes()")
