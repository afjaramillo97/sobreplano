"""The hour of the alerts is the same in Terraform and in the code (SPEC 17b)."""

import re
from datetime import time
from pathlib import Path

from sobreplano.application.send_alerts import SEND_AT
from sobreplano.application.send_news import OPENS

VARIABLES = Path(__file__).parents[2] / "infra" / "variables.tf"


def test_the_schedule_is_the_hour_the_code_counts_from() -> None:
    cron = re.search(r'"send_alerts"\s*=\s*"cron\((\d+) (\d+) ', VARIABLES.read_text("utf-8"))
    assert cron is not None
    assert time(int(cron[2]), int(cron[1])) == SEND_AT.replace(tzinfo=None)


def test_the_news_leave_after_the_alerts() -> None:
    assert SEND_AT.replace(tzinfo=None) < OPENS
