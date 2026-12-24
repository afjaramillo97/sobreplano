"""Which SES events stop the alerts of an address (SPEC 17b)."""

import json
from typing import Any

import pytest

from sobreplano.domain.alerts import PauseReason
from sobreplano.infrastructure.mail.ses_feedback import paused_addresses

ANA = [{"emailAddress": "ana@example.com"}]


def bounce(kind: str) -> dict[str, Any]:
    return {"eventType": "Bounce", "bounce": {"bounceType": kind, "bouncedRecipients": ANA}}


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (bounce("Permanent"), [("ana@example.com", PauseReason.BOUNCE)]),
        (bounce("Transient"), []),
        (
            {"eventType": "Complaint", "complaint": {"complainedRecipients": ANA}},
            [("ana@example.com", PauseReason.COMPLAINT)],
        ),
        ({"eventType": "Delivery", "delivery": {}}, []),
        ({"unexpected": True}, []),
    ],
)
def test_only_a_permanent_bounce_and_a_complaint_stop_the_alerts(
    event: dict[str, Any], expected: list[tuple[str, PauseReason]]
) -> None:
    assert paused_addresses(json.dumps(event)) == expected


def test_the_plain_text_test_of_sns_is_ignored() -> None:
    assert paused_addresses("Successfully validated SNS topic") == []
