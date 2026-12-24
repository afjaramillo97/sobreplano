"""The maintenance Lambda (SPEC 12) with fake cleanups: no database, no SSM."""

import json
import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import pytest

from sobreplano.application.detect_changes import DetectionReport
from sobreplano.domain.alerts import PauseReason
from sobreplano.domain.errors import MailError
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface import maintenance_handler
from sobreplano.interface.maintenance_handler import (
    CLEANUPS,
    Cleanup,
    MaintenanceFailedError,
    handle,
    handle_alerts,
    handle_detection,
    handle_feedback,
    handle_health,
    handle_news,
    handle_report,
    handle_task,
)

SETTINGS = Settings(database_url="postgresql+psycopg://unused@127.0.0.1:1/unused")
NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)  # 3:00 in Bogotá


def deleted(count: int) -> Cleanup:
    def cleanup(settings: Settings, now: datetime) -> int:
        assert settings is SETTINGS
        assert now == NOW
        return count

    return cleanup


def broken(settings: Settings, now: datetime) -> int:
    raise RuntimeError("database down")


def test_both_cleanups_run_and_their_counts_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    cleanups = {"rate_limit_windows_deleted": deleted(12), "conversations_deleted": deleted(3)}
    with caplog.at_level(logging.INFO):
        counts = handle(lambda: SETTINGS, cleanups, NOW)
    assert counts == {"rate_limit_windows_deleted": 12, "conversations_deleted": 3}
    assert "maintenance rate_limit_windows_deleted=12 conversations_deleted=3" in caplog.text


def test_a_failed_cleanup_does_not_stop_the_other_and_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ran: list[str] = []

    def conversations(settings: Settings, now: datetime) -> int:
        ran.append("conversations")
        return 3

    cleanups = {"rate_limit_windows_deleted": broken, "conversations_deleted": conversations}
    with caplog.at_level(logging.INFO), pytest.raises(MaintenanceFailedError, match="rate_limit"):
        handle(lambda: SETTINGS, cleanups, NOW)
    assert ran == ["conversations"]
    assert "maintenance rate_limit_windows_deleted failed" in caplog.text
    assert "conversations_deleted=3" in caplog.text


def test_the_lambda_runs_both_cleanups() -> None:
    assert list(CLEANUPS) == [
        "rate_limit_windows_deleted",
        "conversations_deleted",
        "unfinished_accounts_deleted",
    ]


# --- The corpus ingestion (SPEC 15c) ----------------------------------------------------------


def test_the_ingest_task_runs_the_dry_run_and_returns_its_plan() -> None:
    calls: list[bool] = []

    def ingest(settings: Settings, apply: bool, out: Callable[[str], None]) -> int:
        assert settings is SETTINGS
        calls.append(apply)
        out("plan:")
        out("  minimum wage 2027: 2000000 (Decreto 1600 de 2026)")
        return 0

    result = handle_task(lambda: SETTINGS, {"task": "ingest_regulations"}, ingest)
    assert calls == [False]
    assert result == {
        "task": "ingest_regulations",
        "apply": False,
        "exit_code": 0,
        "lines": ["plan:", "  minimum wage 2027: 2000000 (Decreto 1600 de 2026)"],
    }
    applied = handle_task(lambda: SETTINGS, {"task": "ingest_regulations", "apply": True}, ingest)
    assert applied["apply"] is True
    assert calls == [False, True]


def test_a_failed_ingestion_is_returned_not_raised() -> None:
    def ingest(settings: Settings, apply: bool, out: Callable[[str], None]) -> int:
        out("problems:")
        return 1

    result = handle_task(lambda: SETTINGS, {"task": "ingest_regulations"}, ingest)
    assert result["exit_code"] == 1


@pytest.mark.parametrize(
    "event",
    [{"task": "drop_tables"}, {"task": "ingest_regulations", "apply": "yes"}],
)
def test_unknown_tasks_and_bad_apply_are_refused(event: dict[str, object]) -> None:
    def ingest(settings: Settings, apply: bool, out: Callable[[str], None]) -> int:
        raise AssertionError("must not run")

    with pytest.raises(ValueError):
        handle_task(lambda: SETTINGS, event, ingest)


def test_an_event_without_a_task_still_runs_the_cleanups(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(maintenance_handler, "_cold_start_settings", lambda: SETTINGS)
    monkeypatch.setattr(
        maintenance_handler, "CLEANUPS", {"rate_limit_windows_deleted": deleted_any(seen)}
    )
    assert maintenance_handler.handler({}, None) == {"rate_limit_windows_deleted": 0}
    assert seen == ["cleanup"]


def deleted_any(seen: list[str]) -> Cleanup:
    def cleanup(settings: Settings, now: datetime) -> int:
        seen.append("cleanup")
        return 0

    return cleanup


# --- The weekly health report (SPEC 16) -------------------------------------------------------


def test_the_health_task_publishes_its_findings_as_a_metric(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def send_report(settings: Settings, now: datetime) -> int:
        assert settings is SETTINGS
        return 4

    monkeypatch.setattr(maintenance_handler, "_cold_start_settings", lambda: SETTINGS)
    monkeypatch.setattr(maintenance_handler.catalog_health, "send_report", send_report)
    result = maintenance_handler.handler({"task": "catalog_health"}, None)
    assert result == {"task": "catalog_health", "findings": 4}
    # The embedded metric format needs the whole line to be the JSON.
    line = json.loads(capsys.readouterr().out)
    assert line["CatalogAnomalies"] == 4
    [metric] = line["_aws"]["CloudWatchMetrics"]
    assert metric["Metrics"] == [{"Name": "CatalogAnomalies"}]


def test_a_report_that_cannot_be_sent_fails_the_invocation() -> None:
    def report(settings: Settings, now: datetime) -> int:
        raise MailError("REPORT_EMAIL_TO is not set")

    with pytest.raises(MailError):
        handle_health(lambda: SETTINGS, report, NOW)


# --- The developers' monthly reports (SPEC 16) ------------------------------------------------


@pytest.mark.parametrize(
    ("event", "month"),
    [
        ({"task": "developer_report"}, None),
        ({"task": "developer_report", "month": "2026-12"}, "2026-12"),
    ],
)
def test_the_report_task_passes_the_month_it_is_given(
    monkeypatch: pytest.MonkeyPatch, event: dict[str, str], month: str | None
) -> None:
    asked: list[str | None] = []

    def send_reports(settings: Settings, now: datetime, month: str | None) -> list[str]:
        asked.append(month)
        return ["a.html", "a.csv"]

    monkeypatch.setattr(maintenance_handler, "_cold_start_settings", lambda: SETTINGS)
    monkeypatch.setattr(maintenance_handler.report_developer_clicks, "send_reports", send_reports)
    assert maintenance_handler.handler(event, None) == {"task": "developer_report", "files": 2}
    assert asked == [month]


def test_a_month_that_is_not_text_is_refused() -> None:
    def report(settings: Settings, now: datetime, month: str | None) -> list[str]:
        raise AssertionError("must not run")

    with pytest.raises(ValueError, match="YYYY-MM"):
        handle_report(lambda: SETTINGS, {"month": 202612}, report, NOW)


def test_the_detection_answers_with_totals_only() -> None:
    report = DetectionReport(("capital",), (), 2)
    result = handle_detection(lambda: SETTINGS, lambda _settings, _now: report, NOW)
    assert result == {
        "task": "detect_changes",
        "developers": 1,
        "changes": 0,
        "held": 0,
        "matches": 2,
    }


def test_the_alerts_answer_with_a_total_and_their_failure_is_raised() -> None:
    assert handle_alerts(lambda: SETTINGS, lambda _settings, _now: 3, NOW) == {
        "task": "send_alerts",
        "total": 3,
    }

    def refused(settings: Settings, now: datetime) -> int:
        raise MailError("SES refused the email")

    with pytest.raises(MailError):
        handle_alerts(lambda: SETTINGS, refused, NOW)


def test_the_news_answer_with_their_lines_and_a_refusal_is_not_raised() -> None:
    asked: list[tuple[str, bool]] = []

    def run(settings: Settings, name: str, apply: bool, out: Callable[[str], None]) -> int:
        asked.append((name, apply))
        out("not sent: the minimum wage of 2027 is not loaded yet")
        return 1

    event = {"task": "send_news", "news": "2027-01-08-wage"}
    answer = handle_news(lambda: SETTINGS, event, run)
    assert answer["exit_code"] == 1 and answer["apply"] is False
    assert answer["lines"] == ["not sent: the minimum wage of 2027 is not loaded yet"]
    handle_news(lambda: SETTINGS, {**event, "apply": True}, run)
    assert asked == [("2027-01-08-wage", False), ("2027-01-08-wage", True)]
    for broken_event in ({"task": "send_news"}, {**event, "apply": "true"}):
        with pytest.raises(ValueError, match="news must be text"):
            handle_news(lambda: SETTINGS, broken_event, run)


@pytest.mark.parametrize("task", ["detect_changes", "send_alerts"])
def test_the_handler_knows_the_alert_tasks(task: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def detect(settings: Settings, now: datetime) -> DetectionReport:
        return DetectionReport((), (), 0)

    def send(settings: Settings, now: datetime) -> int:
        return 0

    monkeypatch.setattr(maintenance_handler, "_cold_start_settings", lambda: SETTINGS)
    monkeypatch.setattr(maintenance_handler.detect_changes, "detect", detect)
    monkeypatch.setattr(maintenance_handler.send_alerts, "send", send)
    assert maintenance_handler.handler({"task": task}, None)["task"] == task


def test_a_complaint_stops_the_alerts_and_no_address_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asked: list[tuple[str, PauseReason]] = []

    def pause(settings: Settings, addresses: Sequence[tuple[str, PauseReason]]) -> int:
        asked.extend(addresses)
        return len(addresses)

    recipients = [{"emailAddress": "ana@example.com"}]
    message = {"eventType": "Complaint", "complaint": {"complainedRecipients": recipients}}
    event = {"Records": [{"Sns": {"Message": json.dumps(message)}}]}
    with caplog.at_level(logging.INFO):
        result = handle_feedback(lambda: SETTINGS, event, pause)
    assert result == {"task": "mail_feedback", "paused": 1}
    assert asked == [("ana@example.com", PauseReason.COMPLAINT)]
    assert "ana@example.com" not in caplog.text
