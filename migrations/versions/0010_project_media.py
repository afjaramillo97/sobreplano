"""Project media: URLs of the developers' images, tours and videos, and media_allowed.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-08 10:27:23.821472
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
# https only, except the fictitious catalog's local file server (SPEC 14, step 9).
SAFE_URL = "(length({0}) <= 500 AND ({0} LIKE 'https://%' OR {0} LIKE 'http://127.0.0.1:4410/%'))"


def upgrade() -> None:
    """Apply this revision.

    project_media holds URLs only: the browser loads each file from the developer
    (constitution 1.2.0, principle 3). It is replaced on every read of a page, so it is not
    append-only. media_allowed starts true for every developer.
    """
    op.create_table(
        "project_media",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "image",
                "tour",
                "video",
                "floor_plan",
                name="media_kind",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("unit_type_id", sa.Uuid(), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("thumb_url", sa.Text(), nullable=True),
        sa.Column("width", sa.SmallInteger(), nullable=True),
        sa.Column("thumb_width", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(SAFE_URL.format("url"), name=op.f("ck_project_media_url_safe")),
        sa.CheckConstraint(
            f"thumb_url IS NULL OR {SAFE_URL.format('thumb_url')}",
            name=op.f("ck_project_media_thumb_url_safe"),
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_project_media_position_not_negative")),
        sa.CheckConstraint(
            "width IS NULL OR width > 0", name=op.f("ck_project_media_width_positive")
        ),
        sa.CheckConstraint(
            "thumb_width IS NULL OR thumb_width > 0",
            name=op.f("ck_project_media_thumb_width_positive"),
        ),
        sa.CheckConstraint(
            "kind IN ('image', 'floor_plan')"
            " OR (thumb_url IS NULL AND width IS NULL AND thumb_width IS NULL)",
            name=op.f("ck_project_media_sizes_only_for_images"),
        ),
        sa.CheckConstraint(
            "kind <> 'floor_plan' OR unit_type_id IS NOT NULL",
            name=op.f("ck_project_media_floor_plan_has_unit_type"),
        ),
        sa.CheckConstraint(
            "kind IN ('floor_plan', 'tour') OR unit_type_id IS NULL",
            name=op.f("ck_project_media_unit_type_only_for_plans_and_tours"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_media_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unit_type_id"],
            ["unit_types.id"],
            name=op.f("fk_project_media_unit_type_id_unit_types"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_media")),
        sa.UniqueConstraint(
            "project_id", "kind", "url", name=op.f("uq_project_media_project_id_kind_url")
        ),
        sa.UniqueConstraint(
            "project_id",
            "kind",
            "position",
            name=op.f("uq_project_media_project_id_kind_position"),
        ),
    )
    op.create_index(op.f("ix_project_media_project_id"), "project_media", ["project_id"])
    # One floor plan and one tour per unit type; also the index of the unit_type_id key.
    op.create_index(
        "ux_project_media_unit_type",
        "project_media",
        ["unit_type_id", "kind"],
        unique=True,
        postgresql_where=sa.text("unit_type_id IS NOT NULL"),
    )
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    op.execute("ALTER TABLE project_media ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON project_media FROM {API_ROLES}")

    op.add_column(
        "developers",
        sa.Column("media_allowed", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )


def downgrade() -> None:
    """Revert this revision; the stored media URLs are lost (the next scrape reads them again)."""
    op.drop_column("developers", "media_allowed")
    op.drop_index("ux_project_media_unit_type", table_name="project_media")
    op.drop_index(op.f("ix_project_media_project_id"), table_name="project_media")
    op.drop_table("project_media")
