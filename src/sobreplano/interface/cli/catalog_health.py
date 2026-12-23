"""Weekly health report of the catalog (SPEC 16): print it, or email it with --send."""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import boto3
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.catalog_health import ReportCatalogHealth
from sobreplano.domain.errors import MailError
from sobreplano.domain.mail import Email
from sobreplano.domain.ports import Mailer
from sobreplano.infrastructure.db.catalog_health_query import (
    SqlCatalogHealthSource,
    SqlCatalogSnapshotRepository,
)
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.db.regulation_search import SqlRegulationCatalog
from sobreplano.infrastructure.db.site_event_repository import SqlSiteEventRepository
from sobreplano.infrastructure.mail.ses_mailer import SesClient, SesMailer
from sobreplano.infrastructure.settings import Settings, load_settings

BOGOTA = ZoneInfo("America/Bogota")


class PrintMailer:
    """Mailer that prints the email's text instead of sending it."""

    def send(self, email: Email) -> None:
        """Print the subject, the text and the names of the attachments."""
        print(email.subject, email.text, *(a.filename for a in email.attachments), sep="\n")


def build_mailer(settings: Settings) -> Mailer:
    """The SES mailer of the configured addresses.

    Raises:
        MailError: if REPORT_EMAIL_TO is not set.
    """
    if not settings.report_email_to:
        raise MailError("REPORT_EMAIL_TO is not set")
    client: SesClient = boto3.client("sesv2")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType, reportAssignmentType]
    return SesMailer(client, settings.report_email_from, settings.report_email_to)


def run(settings: Settings, now: datetime, mailer: Mailer, *, keep: bool) -> int:
    """Report the catalog's health on the day of now in Bogotá; how many findings it has.

    keep saves the snapshot next week's report compares with.
    """
    # NullPool: in a frozen Lambda a pooled connection would outlive the invocation.
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            report = ReportCatalogHealth(
                SqlCatalogHealthSource(session),
                SqlCatalogSnapshotRepository(session),
                SqlRegulationCatalog(session),
                SqlSiteEventRepository(session),
                mailer,
            ).run(now.astimezone(BOGOTA).date())
            if keep:
                session.commit()
            return report.total
    finally:
        engine.dispose()


def send_report(settings: Settings, now: datetime) -> int:
    """Email the report and keep its snapshot: what the maintenance Lambda runs on Mondays."""
    return run(settings, now, build_mailer(settings), keep=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Print or send the report; exits 2 on bad configuration and 1 if it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="email it and keep the snapshot")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    now = datetime.now(UTC)
    try:
        if args.send:
            print(f"{send_report(settings, now)} findings sent")
        else:
            run(settings, now, PrintMailer(), keep=False)
    except (MailError, SQLAlchemyError) as error:
        print(f"report failed: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
