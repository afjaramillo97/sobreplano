"""The maintenance Lambda (SPEC 12) with fake cleanups: no database, no SSM."""

import logging
from datetime import UTC, datetime

import pytest

from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.maintenance_handler import (
    CLEANUPS,
    Cleanup,
    MaintenanceFailedError,
    handle,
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
    assert list(CLEANUPS) == ["rate_limit_windows_deleted", "conversations_deleted"]
