"""Send the alerts of the day (SPEC 17b): to the owner in shadow, or to who asked for them."""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime

import boto3
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.send_alerts import SendAlerts, SendShadowAlerts
from sobreplano.domain.alerts import PauseReason
from sobreplano.domain.errors import MailError
from sobreplano.domain.ports import Mailer
from sobreplano.infrastructure.db.alert_recipient_query import SqlAlertRecipientQuery
from sobreplano.infrastructure.db.catalog_change_repository import (
    SqlAlertSendRepository,
    SqlCatalogChangeRepository,
)
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.db.follow_repository import (
    SqlAlertPreferencesRepository,
    SqlFollowRepository,
    SqlSavedSearchRepository,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday
from sobreplano.infrastructure.mail.ses_mailer import SesClient, SesMailer
from sobreplano.infrastructure.settings import AlertsMode, Settings, load_settings
from sobreplano.interface.cli.catalog_health import PrintMailer, build_mailer


def run_shadow(settings: Settings, now: datetime, mailer: Mailer) -> int:
    """Send the owner's copies; how many left."""
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            changes = SqlCatalogChangeRepository(session)
            return SendShadowAlerts(changes, is_colombian_holiday, mailer)(now)
    finally:
        engine.dispose()


def run_live(settings: Settings, now: datetime, mailer: Mailer, *, keep: bool) -> int:
    """Send each account its email; how many left. Without keep nothing is claimed.

    Raises:
        MailError: if ALERT_LINK_KEY is not set, or some email failed: the others were sent.
    """
    if settings.alert_link_key is None:
        raise MailError("ALERT_LINK_KEY is not set: the emails would have no way out")
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            report = SendAlerts(
                recipients=SqlAlertRecipientQuery(session),
                follows=SqlFollowRepository(session),
                searches=SqlSavedSearchRepository(session),
                changes=SqlCatalogChangeRepository(session),
                sends=SqlAlertSendRepository(session),
                listings=SqlProjectListingQuery(session),
                is_holiday=is_colombian_holiday,
                mailer=mailer,
                link_key=settings.alert_link_key.get_secret_value().encode(),
                commit=session.commit if keep else session.flush,
            )(now)
    finally:
        engine.dispose()
    if report.failed:
        raise MailError(f"{report.failed} alerts failed, {report.sent} were sent")
    return report.sent


def build_alert_mailer(settings: Settings) -> Mailer:
    """The SES mailer of the alerts: their own sender, so a complaint never touches the codes."""
    client: SesClient = boto3.client("sesv2")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType, reportAssignmentType]
    return SesMailer(
        client,
        settings.alert_email_from,
        configuration_set=settings.alert_configuration_set,
    )


def send(settings: Settings, now: datetime) -> int:
    """What the maintenance Lambda runs every morning; how many emails left, never to whom."""
    if settings.alerts_mode is AlertsMode.LIVE:
        return run_live(settings, now, build_alert_mailer(settings), keep=True)
    return run_shadow(settings, now, build_mailer(settings))


def pause(settings: Settings, addresses: Sequence[tuple[str, PauseReason]]) -> int:
    """Stop the alerts of the accounts behind these addresses; how many there were."""
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            preferences = SqlAlertPreferencesRepository(session)
            paused = sum(preferences.pause(email, reason) for email, reason in addresses)
            session.commit()
            return paused
    finally:
        engine.dispose()


def _print(settings: Settings, now: datetime) -> int:
    if settings.alerts_mode is AlertsMode.LIVE:
        return run_live(settings, now, PrintMailer(), keep=False)
    return run_shadow(settings, now, PrintMailer())


def main(argv: Sequence[str] | None = None) -> int:
    """Print or send the emails of today; exits 2 on bad configuration and 1 if it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="send them instead of printing")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    now = datetime.now(UTC)
    try:
        sent = send(settings, now) if args.send else _print(settings, now)
    except (MailError, SQLAlchemyError) as error:
        print(f"alerts failed: {error}")
        return 1
    print(f"{settings.alerts_mode}: {sent} sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
