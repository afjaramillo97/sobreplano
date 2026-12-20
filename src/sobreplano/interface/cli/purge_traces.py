"""Delete Langfuse traces older than 7 days, except those of conversations still alive.

python -m sobreplano.interface.cli.purge_traces [--apply] [--max-requests N]

A one-time catch-up for traces left from before SPEC 15b, and the tool to run if the nightly
cleanup could not reach Langfuse. A dry run by default: it counts and deletes nothing. Langfuse
Hobby allows 50 delete requests a day of up to 1,000 traces each, so a run stops at
--max-requests (40 by default, leaving room for the nightly cleanup) and the next day's run
goes on. Production does not trace today (no LANGFUSE_* in its Lambdas), so this only acts on
the project whose keys are in the environment.
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError

from sobreplano.infrastructure.advisor.trace_deletion import (
    CLEANUP_DELETE_REQUESTS,
    DAILY_DELETE_REQUESTS,
    build_trace_deleter,
)
from sobreplano.infrastructure.advisor.tracing import langfuse_client
from sobreplano.infrastructure.db.advisor_thread_repository import SqlAdvisorThreadRepository
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.settings import load_settings
from sobreplano.interface.cli.advisor_cleanup import RETENTION_DAYS

DEFAULT_MAX_REQUESTS = DAILY_DELETE_REQUESTS - CLEANUP_DELETE_REQUESTS


def main(argv: Sequence[str] | None = None) -> int:
    """Count (or with --apply delete) old traces; 0 when done, 1 when some are left, 2 on bad
    configuration or without Langfuse keys."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete; default is a dry run")
    parser.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS)
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    traces = build_trace_deleter(langfuse_client(settings), args.max_requests)
    if traces is None:
        print("no Langfuse keys: nothing to purge")
        return 2
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    engine = create_db_engine(settings.database_url)
    try:
        with create_session_factory(engine)() as session:
            # Every conversation still stored: their traces go with them, not before.
            alive = SqlAdvisorThreadRepository(session).list_inactive_since(now + timedelta(days=1))
    finally:
        engine.dispose()
    result = traces.purge_before(
        cutoff, [str(thread_id) for thread_id in alive], dry_run=not args.apply
    )
    if not args.apply:
        print(f"{result.left} traces started before {cutoff:%Y-%m-%d %H:%M} UTC would be deleted")
        return 0
    print(f"{result.deleted} traces deleted in {result.requests} requests; {result.left} left")
    return 0 if result.finished else 1


if __name__ == "__main__":
    raise SystemExit(main())
