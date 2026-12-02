"""AWS Lambda entry point of the daily cleanups (SPEC 12): old rate limit windows and chats."""

import functools
import logging
import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

import boto3

from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.cli.advisor_cleanup import delete_inactive
from sobreplano.interface.cli.prune_rate_limits import prune
from sobreplano.interface.ssm_settings import SsmClient, settings_from_ssm

logger = logging.getLogger(__name__)

# Settings and "now" -> how many rows the cleanup deleted.
Cleanup = Callable[[Settings, datetime], int]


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


# NullPool: a pooled connection would outlive the invocation in a frozen Lambda.
CLEANUPS: dict[str, Cleanup] = {
    "rate_limit_windows_deleted": lambda settings, now: prune(settings, now, null_pool=True),
    "conversations_deleted": lambda settings, now: delete_inactive(settings, now, null_pool=True),
}


@functools.cache
def _cold_start_settings() -> Settings:
    # Once per container: a warm invocation reuses the secrets instead of calling SSM again.
    client: SsmClient = boto3.client("ssm")  # pyright: ignore[reportUnknownMemberType]
    return settings_from_ssm(client, os.environ)


def handler(event: Mapping[str, Any], context: object) -> dict[str, int]:
    """Lambda entry point (sobreplano.interface.maintenance_handler.handler); ignores the event."""
    return handle(_cold_start_settings, CLEANUPS, datetime.now(UTC))


# The Lambda runtime installs its own handler on the root logger; only the levels change.
logging.getLogger().setLevel(logging.INFO)
for _noisy in ("botocore", "boto3", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
