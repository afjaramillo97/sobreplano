"""Delete the users of Supabase Auth who never finished their account (SPEC 17a).

A code never used, or the last screen left halfway, leaves an email that nobody authorized
Sobreplano to keep: it goes a day later.
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import ValidationError

from sobreplano.domain.accounts import UNFINISHED_ACCOUNT_AGE
from sobreplano.infrastructure.db.account_repository import SqlAccountRepository
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.settings import Settings, load_settings


def delete_unfinished(settings: Settings, now: datetime, *, null_pool: bool = False) -> int:
    """Delete the users created over 24 hours before now without an account; how many.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: if the database fails; nothing is deleted then.
    """
    engine = create_db_engine(settings.database_url, null_pool=null_pool)
    try:
        with create_session_factory(engine)() as session:
            deleted = SqlAccountRepository(session).delete_unfinished(now - UNFINISHED_ACCOUNT_AGE)
            session.commit()
            return deleted
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Delete the unfinished users and print how many; exits 2 on bad configuration."""
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    print(f"{delete_unfinished(settings, datetime.now(UTC))} unfinished accounts deleted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
