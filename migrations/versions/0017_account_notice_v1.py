"""The account permission, version 1, with the hashes of its notice (SPEC 17a).

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23 10:00:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# SHA-256 of legal/notices/account/v1.{es,en}.md after normalize_notice.
# tests/unit/test_legal_texts.py checks them against the files.
ACCOUNT_V1_HASHES = {
    "es": "76f98214b84ef30f49c3ce1fe533ef9e834e1a0925a43a916205859b8ab86a94",
    "en": "944ec9d8ef58f8c990c509ae3c60396439acedee40cc7f74b59ee9021f8ecddc",
}


def upgrade() -> None:
    """Apply this revision."""
    op.execute(
        sa.text(
            "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on) "
            "VALUES ('account', 1, 'active', CAST(:hashes AS jsonb), DATE '2026-12-23')"
        ).bindparams(hashes=json.dumps(ACCOUNT_V1_HASHES))
    )


def downgrade() -> None:
    """Revert this revision; the foreign key refuses it if a permission was already recorded."""
    op.execute("DELETE FROM consent_purposes WHERE code = 'account' AND version = 1")
