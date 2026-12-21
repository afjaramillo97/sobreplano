"""AWS Lambda entry point of the daily cleanups (SPEC 12) and of the corpus ingestion (SPEC 15c).

Without a task the event runs the cleanups: old rate limit windows and chats. The event
{"task": "ingest_regulations", "apply": false|true} runs the ingestion of the corpus baked
into the image (a dry run, or --apply) and returns its plan, for the regulations-ingest
workflow.
"""

import functools
import logging
import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3

from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.cli import ingest_regulations
from sobreplano.interface.cli.advisor_cleanup import delete_inactive
from sobreplano.interface.cli.prune_rate_limits import prune
from sobreplano.interface.ssm_settings import SsmClient, settings_from_ssm

logger = logging.getLogger(__name__)

# Settings and "now" -> how many rows the cleanup deleted.
Cleanup = Callable[[Settings, datetime], int]
# Settings, apply, where its lines go -> the ingestion's exit code.
Ingest = Callable[[Settings, bool, Callable[[str], None]], int]
INGEST_TASK = "ingest_regulations"
# Dockerfile.api copies corpus/ next to the package.
CORPUS = Path(os.environ.get("LAMBDA_TASK_ROOT", ".")) / "corpus"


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


def _ingest(settings: Settings, apply: bool, out: Callable[[str], None]) -> int:
    return ingest_regulations.run(settings, CORPUS, apply=apply, out=out, null_pool=True)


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


def handler(event: Mapping[str, Any] | None, context: object) -> dict[str, Any]:
    """Lambda entry point (sobreplano.interface.maintenance_handler.handler): the ingestion if
    the event names its task, else the daily cleanups (the scheduler's event has no task)."""
    if isinstance(event, Mapping) and "task" in event:
        return handle_task(_cold_start_settings, event, _ingest)
    return dict(handle(_cold_start_settings, CLEANUPS, datetime.now(UTC)))


# The Lambda runtime installs its own handler on the root logger; only the levels change.
logging.getLogger().setLevel(logging.INFO)
for _noisy in ("botocore", "boto3", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
