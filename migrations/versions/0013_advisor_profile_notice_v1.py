"""The advisor_profile v1 notice no longer says the policy names the provider: its new hashes.

The notice was corrected before anyone saw it (SPEC 15b, 2026-12-20): the site was not deployed
and no consent event existed, so it stays version 1. 0012 seeded the first text's hashes.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-20 11:00:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# SHA-256 of legal/notices/advisor_profile/v1.{es,en}.md after normalize_notice.
# tests/unit/test_legal_texts.py checks them against the files.
ADVISOR_PROFILE_V1_HASHES = {
    "es": "74dbf30eefc2c20a4824e3968b7311f6f6b082858d3e504c0f37a6e6adfc1c2b",
    "en": "8d30aa7d282dd41e06d19e291ff32734df7895c8126f87bb61e0ce72fd9c29e2",
}
PREVIOUS_HASHES = {
    "es": "e2820ffcc8607470f288c2f1173bf0453462d60df128e2e988c18adefa8874d5",
    "en": "552e2cbd7e1006906640d6c327949ebf9b9d8b1787af359550dd34b04d2c8794",
}
_UPDATE = sa.text(
    "UPDATE consent_purposes SET notice_hashes = CAST(:hashes AS jsonb) "
    "WHERE code = 'advisor_profile' AND version = 1"
)


def upgrade() -> None:
    """Apply this revision.

    Refuses to run if an event already answers the first text: then the change would need a v2.
    """
    events = op.get_bind().execute(
        sa.text("SELECT count(*) FROM consent_events WHERE notice_hash IN (:es, :en)"),
        PREVIOUS_HASHES,
    )
    if events.scalar_one():
        raise RuntimeError("consent events answer the first v1 notice: publish a v2 instead")
    op.execute(_UPDATE.bindparams(hashes=json.dumps(ADVISOR_PROFILE_V1_HASHES)))


def downgrade() -> None:
    """Revert this revision."""
    op.execute(_UPDATE.bindparams(hashes=json.dumps(PREVIOUS_HASHES)))
