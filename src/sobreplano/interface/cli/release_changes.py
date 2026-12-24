"""List the held changes of the catalog, and release or discard those of a developer and day."""

import argparse
from collections.abc import Sequence
from datetime import date

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.alert_email import held_lines
from sobreplano.application.detect_changes import ReviewHeldChanges
from sobreplano.domain.alerts import Review
from sobreplano.infrastructure.db.catalog_change_repository import SqlCatalogChangeRepository
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.settings import load_settings


def main(argv: Sequence[str] | None = None) -> int:
    """List them, or decide; exits 2 on bad arguments or configuration and 1 if it fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--developer", help="developer slug")
    parser.add_argument("--day", type=date.fromisoformat, help="YYYY-MM-DD")
    decision = parser.add_mutually_exclusive_group()
    decision.add_argument("--release", action="store_true", help="send them in the next email")
    decision.add_argument("--discard", action="store_true", help="never tell them")
    args = parser.parse_args(argv)
    deciding = args.release or args.discard
    if deciding and not (args.developer and args.day):
        parser.error("--release and --discard need --developer and --day")
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            review = ReviewHeldChanges(SqlCatalogChangeRepository(session))
            if deciding:
                verdict = Review.RELEASED if args.release else Review.DISCARDED
                changes = review(args.developer, args.day, verdict)
                session.commit()
            else:
                verdict = "waiting"
                changes = review.waiting(args.developer, args.day)
    except SQLAlchemyError as error:
        print(f"release failed: {error}")
        return 1
    finally:
        engine.dispose()
    print(*held_lines(changes), f"{len(changes)} {verdict}", sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
