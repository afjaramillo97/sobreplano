"""AWS Lambda entry point of the cleanups, the corpus ingestion and the owner's reports.

Without a task the event runs the cleanups: old rate limit windows, chats and
sign-ups never finished. The event
{"task": "ingest_regulations", "apply": false|true} runs the ingestion of the corpus baked
into the image (a dry run, or --apply) and returns its plan, for the regulations-ingest
workflow. {"task": "catalog_health"} emails the weekly health report of the catalog, and
{"task": "developer_report", "month": "2027-01"} the developers' monthly reports (without a
month, the last whole one). {"task": "detect_changes"} finds what changed in the catalog after
the scrapers, and {"task": "send_alerts"} emails it (SPEC 17b). {"task": "send_news", "news":
"2027-01-08-wage", "apply": false|true} counts who would get a piece of news and sends the owner a
sample, or sends it, for the send-news workflow. An SNS event carries the bounces
and complaints of those emails, which stop them for that account.
"""

import functools
import json
import logging
import os
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3

from sobreplano.application.detect_changes import DetectionReport
from sobreplano.domain.alerts import PauseReason
from sobreplano.infrastructure.mail.ses_feedback import paused_addresses
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.cli import (
    catalog_health,
    detect_changes,
    ingest_regulations,
    report_developer_clicks,
    send_alerts,
    send_news,
)
from sobreplano.interface.cli.account_cleanup import delete_unfinished
from sobreplano.interface.cli.advisor_cleanup import delete_inactive
from sobreplano.interface.cli.prune_rate_limits import prune
from sobreplano.interface.ssm_settings import SsmClient, settings_from_ssm

logger = logging.getLogger(__name__)

# Settings and "now" -> how many rows the cleanup deleted.
Cleanup = Callable[[Settings, datetime], int]
# Settings, apply, where its lines go -> the ingestion's exit code.
Ingest = Callable[[Settings, bool, Callable[[str], None]], int]
INGEST_TASK = "ingest_regulations"
HEALTH_TASK = "catalog_health"
REPORT_TASK = "developer_report"
DETECT_TASK = "detect_changes"
SEND_TASK = "send_alerts"
NEWS_TASK = "send_news"
FEEDBACK_TASK = "mail_feedback"  # not in an event: SNS sends its own
METRIC = "CatalogAnomalies"
# Dockerfile.api copies corpus/ next to the package.
CORPUS = Path(os.environ.get("LAMBDA_TASK_ROOT", ".")) / "corpus"
NEWS = Path(os.environ.get("LAMBDA_TASK_ROOT", ".")) / "news"


class MaintenanceFailedError(RuntimeError):
    """A cleanup failed; raised so Lambda counts an error and the alarm fires."""


def handle(
    load: Callable[[], Settings], cleanups: Mapping[str, Cleanup], now: datetime
) -> dict[str, int]:
    """Run every cleanup, even after one fails, and log how many rows each deleted.

    Returns the count of each cleanup by name.

    Raises:
        MaintenanceFailedError: if any cleanup raised; the others still ran.
    """
    settings = load()
    counts: dict[str, int] = {}
    failed: list[str] = []
    for name, cleanup in cleanups.items():
        try:
            counts[name] = cleanup(settings, now)
        except Exception:
            # Each cleanup is independent: a broken one must not keep the other from running.
            logger.exception("maintenance %s failed", name)
            failed.append(name)
    logger.info("maintenance %s", " ".join(f"{name}={count}" for name, count in counts.items()))
    if failed:
        raise MaintenanceFailedError(f"failed: {', '.join(failed)}")
    return counts


def handle_task(
    load: Callable[[], Settings], event: Mapping[str, Any], ingest: Ingest
) -> dict[str, Any]:
    """Run the ingestion the event asks for and return its exit code and lines.

    A failed ingestion is returned, not raised: the workflow reads the plan and decides.

    Raises:
        ValueError: if the task is unknown or apply is not a boolean.
    """
    task = event.get("task")
    if task != INGEST_TASK:
        raise ValueError(f"unknown task {task!r}")
    apply = event.get("apply", False)
    if not isinstance(apply, bool):
        raise ValueError(f"apply must be true or false, got {apply!r}")
    lines: list[str] = []
    code = ingest(load(), apply, lines.append)
    logger.info("maintenance %s apply=%s exit=%s", task, apply, code)
    for line in lines:
        logger.info("  %s", line)
    return {"task": task, "apply": apply, "exit_code": code, "lines": lines}


def handle_health(
    load: Callable[[], Settings], report: Callable[[Settings, datetime], int], now: datetime
) -> dict[str, Any]:
    """Send the health report and publish how many findings it has as CatalogAnomalies.

    Raises whatever the report raises, so Lambda counts an error and the alarm fires.
    """
    findings = report(load(), now)
    # Embedded metric format: CloudWatch reads the metric from this line, with no permission
    # nor call. It needs the bare JSON, so not the logger.
    metric: dict[str, Any] = {
        "Namespace": "Sobreplano",
        "Dimensions": [[]],
        "Metrics": [{"Name": METRIC}],
    }
    aws: dict[str, Any] = {"Timestamp": int(now.timestamp() * 1000), "CloudWatchMetrics": [metric]}
    print(json.dumps({"_aws": aws, METRIC: findings}))
    return {"task": HEALTH_TASK, "findings": findings}


def handle_report(
    load: Callable[[], Settings],
    event: Mapping[str, Any],
    report: Callable[[Settings, datetime, str | None], list[str]],
    now: datetime,
) -> dict[str, Any]:
    """Store and send the developers' reports; returns how many files it stored.

    Raises whatever the report raises, so Lambda counts an error and the alarm fires.

    Raises:
        ValueError: if month is not text, or not YYYY-MM.
    """
    month = event.get("month")
    if month is not None and not isinstance(month, str):
        raise ValueError(f"month must be YYYY-MM, got {month!r}")
    stored = report(load(), now, month)
    logger.info("maintenance %s month=%s files=%s", REPORT_TASK, month, len(stored))
    return {"task": REPORT_TASK, "files": len(stored)}


def handle_detection(
    load: Callable[[], Settings],
    detect: Callable[[Settings, datetime], DetectionReport],
    now: datetime,
) -> dict[str, Any]:
    """Detect the changes of the day; returns how many were found and held.

    Raises whatever the detection raises, so Lambda counts an error and the alarm fires.
    """
    report = detect(load(), now)
    result = {
        "developers": len(report.developers),
        "changes": len(report.changes),
        "held": len(report.held),
        "matches": report.matches,
    }
    logger.info("maintenance %s %s", DETECT_TASK, result)
    return {"task": DETECT_TASK, **result}


def handle_alerts(
    load: Callable[[], Settings], send: Callable[[Settings, datetime], int], now: datetime
) -> dict[str, Any]:
    """Send the alerts of the day; returns a total, never who got them.

    Raises whatever the sending raises, so Lambda counts an error and the alarm fires.
    """
    told = send(load(), now)
    logger.info("maintenance %s total=%s", SEND_TASK, told)
    return {"task": SEND_TASK, "total": told}


def handle_news(
    load: Callable[[], Settings],
    event: Mapping[str, Any],
    run: Callable[[Settings, str, bool, Callable[[str], None]], int],
) -> dict[str, Any]:
    """Rehearse or send the news the event names; returns its exit code and lines, with totals only.

    As with the ingestion, a refusal is returned and not raised: the workflow shows it.

    Raises:
        ValueError: if the news is not text or apply is not a boolean.
    """
    name, apply = event.get("news"), event.get("apply", False)
    if not isinstance(name, str) or not isinstance(apply, bool):
        raise ValueError(f"news must be text and apply true or false, got {name!r}, {apply!r}")
    lines: list[str] = []
    code = run(load(), name, apply, lines.append)
    logger.info("maintenance %s apply=%s exit=%s", NEWS_TASK, apply, code)
    for line in lines:
        logger.info("  %s", line)
    return {"task": NEWS_TASK, "apply": apply, "exit_code": code, "lines": lines}


def handle_feedback(
    load: Callable[[], Settings],
    event: Mapping[str, Any],
    pause: Callable[[Settings, Sequence[tuple[str, PauseReason]]], int],
) -> dict[str, Any]:
    """Stop the alerts of who bounced or complained; returns a total, never an address.

    Raises whatever the pause raises, so Lambda retries it and the alarm fires.
    """
    messages = [str(record["Sns"]["Message"]) for record in event["Records"]]
    addresses = [found for message in messages for found in paused_addresses(message)]
    paused = pause(load(), addresses) if addresses else 0
    logger.info("maintenance %s paused=%s", FEEDBACK_TASK, paused)
    return {"task": FEEDBACK_TASK, "paused": paused}


def _news(settings: Settings, name: str, apply: bool, out: Callable[[str], None]) -> int:
    return send_news.send(settings, NEWS, name, datetime.now(UTC), apply=apply, out=out)


def _ingest(settings: Settings, apply: bool, out: Callable[[str], None]) -> int:
    return ingest_regulations.run(settings, CORPUS, apply=apply, out=out, null_pool=True)


# NullPool: a pooled connection would outlive the invocation in a frozen Lambda.
CLEANUPS: dict[str, Cleanup] = {
    "rate_limit_windows_deleted": lambda settings, now: prune(settings, now, null_pool=True),
    "conversations_deleted": lambda settings, now: delete_inactive(settings, now, null_pool=True),
    "unfinished_accounts_deleted": lambda settings, now: delete_unfinished(
        settings, now, null_pool=True
    ),
}


@functools.cache
def _cold_start_settings() -> Settings:
    # Once per container: a warm invocation reuses the secrets instead of calling SSM again.
    client: SsmClient = boto3.client("ssm")  # pyright: ignore[reportUnknownMemberType]
    return settings_from_ssm(client, os.environ)


def handler(event: Mapping[str, Any] | None, context: object) -> dict[str, Any]:
    """Lambda entry point (sobreplano.interface.maintenance_handler.handler): the task the
    event names, else the daily cleanups (the scheduler's event has no task)."""
    if isinstance(event, Mapping) and "Records" in event:
        return handle_feedback(_cold_start_settings, event, send_alerts.pause)
    if isinstance(event, Mapping) and event.get("task") == HEALTH_TASK:
        return handle_health(_cold_start_settings, catalog_health.send_report, datetime.now(UTC))
    if isinstance(event, Mapping) and event.get("task") == REPORT_TASK:
        return handle_report(
            _cold_start_settings, event, report_developer_clicks.send_reports, datetime.now(UTC)
        )
    if isinstance(event, Mapping) and event.get("task") == DETECT_TASK:
        return handle_detection(_cold_start_settings, detect_changes.detect, datetime.now(UTC))
    if isinstance(event, Mapping) and event.get("task") == SEND_TASK:
        return handle_alerts(_cold_start_settings, send_alerts.send, datetime.now(UTC))
    if isinstance(event, Mapping) and event.get("task") == NEWS_TASK:
        return handle_news(_cold_start_settings, event, _news)
    if isinstance(event, Mapping) and "task" in event:
        return handle_task(_cold_start_settings, event, _ingest)
    return dict(handle(_cold_start_settings, CLEANUPS, datetime.now(UTC)))


# The Lambda runtime installs its own handler on the root logger; only the levels change.
logging.getLogger().setLevel(logging.INFO)
for _noisy in ("botocore", "boto3", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
