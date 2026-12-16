"""Regulations corpus: legal documents, versioned passages with search columns, minimum wages.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-08 23:27:43.133313
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = "anon, authenticated"
NEW_TABLES = ("legal_documents", "legal_passages", "minimum_wages")
# Must match PASSAGE_TSV in infrastructure/db/models.py and the search query.
PASSAGE_TSV = (
    "setweight(to_tsvector('spanish'::regconfig, extensions.immutable_unaccent(heading)), 'A')"
    " || setweight(to_tsvector('spanish'::regconfig, extensions.immutable_unaccent(text)), 'B')"
)


def upgrade() -> None:
    """Apply this revision.

    A version longer than about 400 tokens is stored in parts, hence `part` in the key.
    unaccent is STABLE, so a generated column cannot call it: the IMMUTABLE wrapper pins the
    dictionary by name. Exact vector search needs no index at ~1,000 passages (SPEC 15a).
    """
    # Supabase keeps extensions out of `public`, as with postgis in 0001.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA extensions")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION extensions.immutable_unaccent(text)
        RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        SET search_path = ''
        AS $$ SELECT extensions.unaccent('extensions.unaccent'::regdictionary, $1) $$
        """
    )
    op.create_table(
        "legal_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "law",
                "decree",
                "resolution",
                "circular",
                "draft",
                "announcement",
                "ficha",
                name="document_kind",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("number", sa.Text(), nullable=True),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "in_force",
                "repealed",
                "draft",
                "announced",
                name="document_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.CHAR(length=64), nullable=True),
        sa.Column("retrieved_on", sa.Date(), nullable=True),
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        sa.Column("review_by", sa.Date(), nullable=True),
        sa.Column(
            "sources",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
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
            "source_url LIKE 'https://%'", name=op.f("ck_legal_documents_source_url_https")
        ),
        sa.CheckConstraint(
            "review_by IS NULL OR review_by >= reviewed_on",
            name=op.f("ck_legal_documents_review_after_read"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legal_documents")),
        sa.UniqueConstraint("slug", name=op.f("uq_legal_documents_slug")),
    )
    op.create_table(
        "legal_passages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("heading", sa.Text(), nullable=False),
        sa.Column("version", sa.SmallInteger(), nullable=False),
        sa.Column("part", sa.SmallInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("amended_by", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed(PASSAGE_TSV, persisted=True),
            nullable=False,
        ),
        sa.Column("embedding", VECTOR(dim=1536), nullable=False),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.CHAR(length=64), nullable=False),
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
            "source_url IS NULL OR source_url LIKE 'https://%'",
            name=op.f("ck_legal_passages_source_url_https"),
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name=op.f("ck_legal_passages_valid_range")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_legal_passages_version_positive")),
        sa.CheckConstraint("part >= 1", name=op.f("ck_legal_passages_part_positive")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["legal_documents.id"],
            name=op.f("fk_legal_passages_document_id_legal_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legal_passages")),
        # Also the index of the document_id key.
        sa.UniqueConstraint(
            "document_id",
            "heading",
            "version",
            "part",
            name=op.f("uq_legal_passages_document_id_heading_version_part"),
        ),
    )
    op.create_index("ix_legal_passages_tsv", "legal_passages", ["tsv"], postgresql_using="gin")
    op.create_table(
        "minimum_wages",
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("amount_cop", sa.Integer(), nullable=False),
        sa.Column("decree", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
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
            "source_url LIKE 'https://%'", name=op.f("ck_minimum_wages_source_url_https")
        ),
        sa.CheckConstraint("amount_cop > 0", name=op.f("ck_minimum_wages_amount_positive")),
        sa.CheckConstraint("year BETWEEN 2000 AND 2100", name=op.f("ck_minimum_wages_year_range")),
        sa.PrimaryKeyConstraint("year", name=op.f("pk_minimum_wages")),
    )
    # Embedding calls are recorded like the advisor's (constitution, principle 5).
    op.drop_constraint(op.f("ck_llm_usage_feature_known"), "llm_usage", type_="check")
    op.create_check_constraint(
        op.f("ck_llm_usage_feature_known"), "llm_usage", "feature IN ('advisor', 'embedding')"
    )
    # Same rule as 0009: RLS on with no policies, and no grant to the Supabase API roles.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {API_ROLES}")


def downgrade() -> None:
    """Revert this revision.

    The vector and unaccent extensions stay: dropping them is not needed to undo the tables.
    """
    op.execute("DELETE FROM llm_usage WHERE feature = 'embedding'")
    op.drop_constraint(op.f("ck_llm_usage_feature_known"), "llm_usage", type_="check")
    op.create_check_constraint(
        op.f("ck_llm_usage_feature_known"), "llm_usage", "feature IN ('advisor')"
    )
    op.drop_table("minimum_wages")
    op.drop_index("ix_legal_passages_tsv", table_name="legal_passages", postgresql_using="gin")
    op.drop_table("legal_passages")
    op.drop_table("legal_documents")
    op.execute("DROP FUNCTION IF EXISTS extensions.immutable_unaccent(text)")
