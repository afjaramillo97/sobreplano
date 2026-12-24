"""The permission for the alert emails, version 1, with the hashes of its notice (SPEC 17b).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-24 16:00:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# SHA-256 of legal/notices/alerts/v1.{es,en}.md after normalize_notice.
# tests/unit/test_legal_texts.py checks them against the files.
ALERTS_V1_HASHES = {
    "es": "4e3a2061f5c850d821be6cca51a55d0f0e195645685682f71ad78443ad690d74",
    "en": "e266b1bebd32c58f88e9a85c1902e4b104f8e0cd5960397ec8d70e1f1a28c15f",
}


def upgrade() -> None:
    """Apply this revision."""
    op.execute(
        sa.text(
            "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on) "
            "VALUES ('alerts', 1, 'active', CAST(:hashes AS jsonb), DATE '2026-12-24')"
        ).bindparams(hashes=json.dumps(ALERTS_V1_HASHES))
    )


def downgrade() -> None:
    """Revert this revision; the foreign key refuses it if a permission was already recorded."""
    op.execute("DELETE FROM consent_purposes WHERE code = 'alerts' AND version = 1")
