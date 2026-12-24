"""Send the alerts of the day (SPEC 17b). For now in shadow: only the owner gets them."""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.send_alerts import SendShadowAlerts
from sobreplano.domain.errors import MailError
from sobreplano.domain.ports import Mailer
from sobreplano.infrastructure.db.catalog_change_repository import SqlCatalogChangeRepository
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday
from sobreplano.infrastructure.settings import Settings, load_settings
from sobreplano.interface.cli.catalog_health import PrintMailer, build_mailer


def run_shadow(settings: Settings, now: datetime, mailer: Mailer) -> int:
    """Send the owner's copy; how many changes it told."""
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            changes = SqlCatalogChangeRepository(session)
            return SendShadowAlerts(changes, is_colombian_holiday, mailer)(now)
    finally:
        engine.dispose()


def send(settings: Settings, now: datetime) -> int:
    """What the maintenance Lambda runs every morning."""
    return run_shadow(settings, now, build_mailer(settings))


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
        told = send(settings, now) if args.send else run_shadow(settings, now, PrintMailer())
    except (MailError, SQLAlchemyError) as error:
        print(f"alerts failed: {error}")
        return 1
    print(f"{told} changes told")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
