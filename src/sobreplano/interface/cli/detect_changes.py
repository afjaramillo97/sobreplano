"""Detect what changed in the catalog since its last photo (SPEC 17b): print it, or --apply."""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.alert_email import change_line
from sobreplano.application.detect_changes import DetectCatalogChanges, DetectionReport
from sobreplano.domain.errors import MailError
from sobreplano.domain.ports import Mailer
from sobreplano.infrastructure.db.catalog_change_repository import SqlCatalogChangeRepository
from sobreplano.infrastructure.db.catalog_health_query import SqlCatalogHealthSource
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.db.follow_repository import SqlSavedSearchRepository
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.settings import Settings, load_settings
from sobreplano.interface.cli.catalog_health import BOGOTA, PrintMailer, build_mailer


def run(settings: Settings, now: datetime, mailer: Mailer, *, apply: bool) -> DetectionReport:
    """Detect the changes of the day of now in Bogotá; without apply nothing is kept."""
    # NullPool: in a frozen Lambda a pooled connection would outlive the invocation.
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            report = DetectCatalogChanges(
                SqlProjectListingQuery(session),
                SqlCatalogHealthSource(session),
                SqlCatalogChangeRepository(session),
                SqlSavedSearchRepository(session),
                mailer,
            )(now.astimezone(BOGOTA).date())
            if apply:
                session.commit()
            return report
    finally:
        engine.dispose()


def detect(settings: Settings, now: datetime) -> DetectionReport:
    """Detect, keep it and email the owner what was held: what the maintenance Lambda runs."""
    return run(settings, now, build_mailer(settings), apply=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the changes of today; exits 2 on bad configuration and 1 if it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="keep them and email the held ones")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    now = datetime.now(UTC)
    try:
        report = (
            detect(settings, now) if args.apply else run(settings, now, PrintMailer(), apply=False)
        )
    except (MailError, SQLAlchemyError) as error:
        print(f"detection failed: {error}")
        return 1
    print(f"developers: {', '.join(report.developers) or 'none'}; searches: {report.matches}")
    for change in report.changes:
        held = f" [{change.held}]" if change.held else ""
        print(f"{change.project}: {change_line(change, named=True)}{held}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
