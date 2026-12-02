"""Delete rate limit windows older than 2 days; sobreplano-maintenance runs it daily (SPEC 12)."""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError

from sobreplano.domain.errors import RateLimitStoreError
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.db.rate_limit_repository import SqlRateLimitRepository
from sobreplano.infrastructure.settings import Settings, load_settings

# Two days keep yesterday's whole day window for the report; IP hashes go no further.
RETENTION = timedelta(days=2)


def prune(settings: Settings, now: datetime, *, null_pool: bool = False) -> int:
    """Delete the windows that started before now minus RETENTION; how many were deleted.

    Raises:
        RateLimitStoreError: if the database fails.
    """
    engine = create_db_engine(settings.database_url, null_pool=null_pool)
    try:
        return SqlRateLimitRepository(create_session_factory(engine)).prune(now - RETENTION)
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Prune old windows; exits 2 on bad configuration and 1 if the database fails."""
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    now = datetime.now(UTC)
    cutoff = now - RETENTION
    try:
        deleted = prune(settings, now)
    except RateLimitStoreError as error:
        print(f"prune failed: {error}")
        return 1
    print(f"{deleted} rate limit windows deleted (started before {cutoff:%Y-%m-%d %H:%M} UTC)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
