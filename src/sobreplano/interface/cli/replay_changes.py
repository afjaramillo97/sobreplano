"""Run the change detector over the whole stored history and print it (SPEC 17b). Read only."""

import argparse
from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.replay_changes import Replay, replay_changes
from sobreplano.domain.changes import Change, ChangeKind
from sobreplano.infrastructure.db.catalog_history_query import SqlCatalogHistoryQuery
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.settings import load_settings


def format_weeks(replay: Replay) -> str:
    """A Markdown table: changes of each kind per week (its Monday), sent and held."""
    runs = [day for days in replay.days.values() for day in days]
    if not runs:
        return "no succeeded runs"
    kinds = [kind for kind in ChangeKind if any(c.kind is kind for c in replay.changes)]
    lines = [
        "| Week of | " + " | ".join(kinds) + " | sent | held |",
        "| --- |" + " ---: |" * (len(kinds) + 2),
    ]
    monday = _monday(min(runs))
    while monday <= max(runs):
        week = [c for c in replay.changes if _monday(c.day) == monday]
        count = Counter(c.kind for c in week)
        held = sum(c.held is not None for c in week)
        cells = [*(count[kind] for kind in kinds), len(week) - held, held]
        lines.append(f"| {monday} | " + " | ".join(map(str, cells)) + " |")
        monday += timedelta(days=7)
    return "\n".join(lines)


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def format_change(change: Change) -> str:
    """One change in one line, with why it is held."""
    parts = [str(change.day), change.developer_slug, change.slug, change.kind]
    if change.unit is not None:
        parts.append(repr(change.unit))
    if change.old_price_cop is not None:
        parts.append(f"{change.old_price_cop:,} ->")
    if change.new_price_cop is not None:
        parts.append(f"{change.new_price_cop:,}")
    if change.move is not None:
        parts.append(f"({change.move:+.1%})")
    if change.held is not None:
        parts.append(f"HELD {change.held}")
    return " ".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the weeks and the changes; exits 2 on bad configuration, 1 if the database fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", help="only the changes of this project (slug)")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    engine = create_db_engine(settings.database_url)
    try:
        with create_session_factory(engine)() as session:
            # The database refuses any write, whatever this code does.
            session.execute(text("SET TRANSACTION READ ONLY"))
            query = SqlCatalogHistoryQuery(session)
            replay = replay_changes(query.histories(), query.run_days())
    except SQLAlchemyError as error:
        print(f"replay failed: {error}")
        return 1
    finally:
        engine.dispose()
    if args.project is None:
        print(format_weeks(replay), end="\n\n")
    for change in replay.changes:
        if args.project in (None, change.slug):
            print(format_change(change))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
