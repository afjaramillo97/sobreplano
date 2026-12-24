"""How the replay prints its weeks and its changes."""

from datetime import date
from uuid import uuid4

from sobreplano.application.replay_changes import Replay
from sobreplano.domain.changes import Change, ChangeKind, HoldReason
from sobreplano.interface.cli.replay_changes import format_change, format_weeks


def change(day: date, held: HoldReason | None = None) -> Change:
    return Change(
        project_id=uuid4(),
        slug="velvet",
        project="Velvet",
        developer_slug="capital",
        day=day,
        kind=ChangeKind.PRICE_DOWN,
        old_price_cop=100_000_000,
        new_price_cop=74_000_000,
        held=held,
    )


def test_every_week_has_a_row_even_without_changes() -> None:
    days = {"capital": [date(2026, 12, 2), date(2026, 12, 16)]}
    changes = [change(date(2026, 12, 2)), change(date(2026, 12, 16), HoldReason.BIG_MOVE)]
    assert format_weeks(Replay(days, changes)).splitlines()[2:] == [
        "| 2026-11-30 | 1 | 1 | 0 |",
        "| 2026-12-07 | 0 | 0 | 0 |",
        "| 2026-12-14 | 1 | 0 | 1 |",
    ]


def test_a_held_change_says_why() -> None:
    line = format_change(change(date(2026, 12, 16), HoldReason.BIG_MOVE))
    assert line == (
        "2026-12-16 capital velvet price_down 100,000,000 -> 74,000,000 (-26.0%) HELD big_move"
    )
