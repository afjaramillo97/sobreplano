"""Catalog status: sale status, VIS class, last day listed, and the project's own "from" price.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-21 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
SALE_STATUSES = ("launch", "selling", "sold_out", "not_housing", "unknown")
HOUSING_CLASSES = ("vis", "vip", "vis_vip", "no_vis", "unknown")
APPEND_ONLY_FUNCTION = """
    CREATE OR REPLACE FUNCTION prevent_price_observation_changes() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path = ''
    AS $$
    BEGIN
        RAISE EXCEPTION {message};
    END;
    $$
"""


def _enum(name: str, values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def upgrade() -> None:
    """Apply this revision.

    last_listed_on starts at the last day a run fetched the project's page, so what left a
    listing before this revision is withdrawn from the first day. Vivaltta left it on
    2026-12-03 and the scraper no longer sees its page, which sold offices: it is set here.
    """
    op.add_column(
        "projects",
        sa.Column(
            "sale_status",
            _enum("sale_status", SALE_STATUSES),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "housing_class",
            _enum("housing_class", HOUSING_CLASSES),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
    )
    op.add_column("projects", sa.Column("last_listed_on", sa.Date(), nullable=True))
    op.add_column("projects", sa.Column("whatsapp_number", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_projects_whatsapp_number_digits"),
        "projects",
        "whatsapp_number IS NULL OR whatsapp_number ~ '^[0-9]{10,15}$'",
    )
    op.add_column("unit_types", sa.Column("sold_on", sa.Date(), nullable=True))

    op.create_table(
        "project_price_observations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("price_cop", sa.BigInteger(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "price_cop > 0", name=op.f("ck_project_price_observations_price_positive")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_price_observations_project_id_projects"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_price_observations")),
        # Also the index of the project_id key.
        sa.UniqueConstraint(
            "project_id",
            "observed_on",
            name=op.f("uq_project_price_observations_project_id_observed_on"),
        ),
    )
    # The same append-only rule as price_observations (constitution, principle 2); the
    # shared function now names the table that refused the change.
    op.execute(APPEND_ONLY_FUNCTION.format(message="'% is append-only', TG_TABLE_NAME"))
    op.execute(
        """
        CREATE TRIGGER project_price_observations_no_update_delete
        BEFORE UPDATE OR DELETE ON project_price_observations
        FOR EACH ROW EXECUTE FUNCTION prevent_price_observation_changes()
        """
    )
    op.execute(
        """
        CREATE TRIGGER project_price_observations_no_truncate
        BEFORE TRUNCATE ON project_price_observations
        FOR EACH STATEMENT EXECUTE FUNCTION prevent_price_observation_changes()
        """
    )
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    op.execute("ALTER TABLE project_price_observations ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON project_price_observations FROM {API_ROLES}")

    # One row per weekly health report: what the next one compares statuses and galleries with.
    op.create_table(
        "catalog_snapshots",
        sa.Column("taken_on", sa.Date(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("taken_on", name=op.f("pk_catalog_snapshots")),
    )
    op.execute("ALTER TABLE catalog_snapshots ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON catalog_snapshots FROM {API_ROLES}")

    op.execute(
        """
        UPDATE projects SET last_listed_on = seen.run_on
        FROM (
            SELECT scraped_pages.url, max(scrape_runs.run_on) AS run_on
            FROM scraped_pages JOIN scrape_runs ON scrape_runs.id = scraped_pages.scrape_run_id
            GROUP BY scraped_pages.url
        ) AS seen
        WHERE seen.url = projects.source_url
        """
    )
    op.execute("UPDATE projects SET sale_status = 'not_housing' WHERE slug = 'vivaltta'")


def downgrade() -> None:
    """Revert this revision; the projects' own "from" prices are lost."""
    op.drop_table("catalog_snapshots")
    op.drop_table("project_price_observations")
    op.execute(APPEND_ONLY_FUNCTION.format(message="'price_observations is append-only'"))
    op.drop_column("unit_types", "sold_on")
    op.drop_constraint(op.f("ck_projects_whatsapp_number_digits"), "projects")
    op.drop_column("projects", "whatsapp_number")
    op.drop_column("projects", "last_listed_on")
    op.drop_column("projects", "housing_class")
    op.drop_column("projects", "sale_status")
