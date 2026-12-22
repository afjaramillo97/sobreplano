"""Monthly report of views and clicks per developer (SPEC 16): store it, email it with --send."""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.developer_report import ReportDevelopers
from sobreplano.domain.developer_report import Month
from sobreplano.domain.errors import DomainValidationError, MailError
from sobreplano.domain.ports import Mailer
from sobreplano.infrastructure.db.developer_report_query import SqlDeveloperReportSource
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.reports.store import build_report_store
from sobreplano.infrastructure.settings import Settings, load_settings
from sobreplano.interface.cli.catalog_health import PrintMailer, build_mailer

BOGOTA = ZoneInfo("America/Bogota")


def run(
    settings: Settings, month: Month, mailer: Mailer, developer: str | None = None
) -> list[str]:
    """Store the month's reports in REPORT_STORE and hand their email to the mailer.

    Returns where each file is. Raises DomainValidationError for an unknown developer.
    """
    # NullPool: in a frozen Lambda a pooled connection would outlive the invocation.
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            return ReportDevelopers(
                SqlDeveloperReportSource(session), build_report_store(settings.report_store), mailer
            ).run(month, developer)
    finally:
        engine.dispose()


def send_reports(settings: Settings, now: datetime, month: str | None = None) -> list[str]:
    """Store and email every developer's report: what the maintenance Lambda runs on day 1.

    Without a month it is the last whole one before now in Bogotá.
    """
    wanted = Month.parse(month) if month else Month.before(now.astimezone(BOGOTA).date())
    return run(settings, wanted, build_mailer(settings))


def main(argv: Sequence[str] | None = None) -> int:
    """Store and print, or send, the reports; exits 2 on bad arguments and 1 if it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--developer", help="slug of one developer; every one by default")
    parser.add_argument("--month", help="YYYY-MM; the last whole month by default")
    parser.add_argument("--send", action="store_true", help="email the reports as well")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        today = datetime.now(UTC).astimezone(BOGOTA).date()
        month = Month.parse(args.month) if args.month else Month.before(today)
        mailer = build_mailer(settings) if args.send else PrintMailer()
        stored = run(settings, month, mailer, args.developer)
    except (ValidationError, DomainValidationError) as error:
        print(f"bad arguments or configuration: {error}")
        return 2
    except (MailError, SQLAlchemyError, BotoCoreError, ClientError) as error:
        print(f"report failed: {error}")
        return 1
    print(*stored, sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
