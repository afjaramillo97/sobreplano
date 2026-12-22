"""Project events: daily totals of views and clicks per project, with nothing about who made them.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-21 23:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
EVENT_KINDS = ("view", "site", "whatsapp", "tour", "video", "plan", "advisor_link")


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "project_events_daily",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                *EVENT_KINDS,
                name=op.f("ck_project_events_daily_event_kind"),
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.CheckConstraint("count > 0", name=op.f("ck_project_events_daily_count_positive")),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_events_daily_project_id_projects"),
        ),
        # The project first: it is also the index of its key.
        sa.PrimaryKeyConstraint("project_id", "day", "kind", name=op.f("pk_project_events_daily")),
    )
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    op.execute("ALTER TABLE project_events_daily ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON project_events_daily FROM {API_ROLES}")


def downgrade() -> None:
    """Revert this revision; the counts are lost."""
    op.drop_table("project_events_daily")
