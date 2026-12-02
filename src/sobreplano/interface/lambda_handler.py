"""AWS Lambda entry point: reads the secrets from SSM and scrapes one developer per event."""

import functools
import logging
import os
from collections.abc import Callable, Mapping
from typing import Any

import boto3
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from sobreplano.application.scrape_developer import ScrapeReport
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.composition import format_summary, run_scrape
from sobreplano.interface.ssm_settings import SsmClient, settings_from_ssm

logger = logging.getLogger(__name__)


class ScrapeEvent(BaseModel):
    """The event the scheduler sends: {"developer": "londono-gomez", "limit": null}."""

    model_config = ConfigDict(extra="forbid")

    developer: str = Field(min_length=1)
    limit: int | None = Field(default=None, ge=1)


class ScrapeFailedError(RuntimeError):
    """The run ended as failed; raised so Lambda counts an error, the alarm fires and the
    scheduler retries (safe: a run is idempotent within the day)."""


ScrapeRunner = Callable[[Settings, ScrapeEvent], ScrapeReport]

_REPORT = TypeAdapter(ScrapeReport)


def handle(
    raw_event: Mapping[str, Any], load: Callable[[], Settings], runner: ScrapeRunner
) -> dict[str, Any]:
    """Validate the event, load the settings, run the scrape and return the report as JSON.

    The event is validated first, so a malformed one never reaches SSM.

    Raises:
        pydantic.ValidationError: if the event is malformed.
        ScrapeFailedError: if the run failed (a skipped run is not an error).
    """
    event = ScrapeEvent.model_validate(raw_event)
    settings = load()
    report = runner(settings, event)
    logger.info(
        "%s\n%s", event.developer, format_summary(report, settings.extraction_model, dry_run=False)
    )
    if report.status is ScrapeRunStatus.FAILED:
        raise ScrapeFailedError(f"{event.developer}: run {report.status}: {report.error}")
    return _REPORT.dump_python(report, mode="json")


def _run(settings: Settings, event: ScrapeEvent) -> ScrapeReport:
    # NullPool: a pooled connection would outlive the invocation in a frozen Lambda.
    return run_scrape(settings, event.developer, limit=event.limit, dry_run=False, null_pool=True)


@functools.cache
def _cold_start_settings() -> Settings:
    # Once per container: warm invocations reuse the secrets instead of calling SSM again.
    client: SsmClient = boto3.client("ssm")  # pyright: ignore[reportUnknownMemberType]
    return settings_from_ssm(client, os.environ)


def handler(event: Mapping[str, Any], context: object) -> dict[str, Any]:
    """Lambda entry point (sobreplano.interface.lambda_handler.handler)."""
    return handle(event, _cold_start_settings, _run)


# The Lambda runtime installs its own handler on the root logger; only the levels change.
logging.getLogger().setLevel(logging.INFO)
for _noisy in ("httpx", "httpx2", "openai", "botocore", "boto3", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
