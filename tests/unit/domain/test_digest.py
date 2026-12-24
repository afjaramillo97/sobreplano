"""The net changes an email tells when it covers several days (SPEC 17b)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

import pytest

from sobreplano.domain.changes import Change, ChangeKind
from sobreplano.domain.digest import net_changes, project_news

M = 1_000_000
K = ChangeKind
UP, DOWN = K.PRICE_UP, K.PRICE_DOWN


def change(
    day: int,
    kind: ChangeKind,
    old: float | None = None,
    new: float | None = None,
    unit: str | None = None,
    slug: str = "velvet",
) -> Change:
    return Change(
        project_id=uuid5(NAMESPACE_URL, slug),
        slug=slug,
        project=slug.title(),
        developer_slug="capital",
        day=date(2026, 12, day),
        kind=kind,
        unit_id=uuid5(NAMESPACE_URL, unit) if unit else None,
        unit=unit,
        area_m2=Decimal(62) if unit else None,
        old_price_cop=round(old * M) if old else None,
        new_price_cop=round(new * M) if new else None,
    )


def net(*changes: Change) -> list[tuple[int, ChangeKind, float | None, float | None]]:
    return [
        (
            c.day.day,
            c.kind,
            c.old_price_cop and c.old_price_cop / M,
            c.new_price_cop and c.new_price_cop / M,
        )
        for c in net_changes(changes)
    ]


def test_a_price_that_came_back_is_not_told() -> None:
    assert net(change(14, DOWN, 310, 298, "A"), change(16, UP, 298, 310, "A")) == []


def test_two_moves_are_told_as_one() -> None:
    moves = change(14, DOWN, 310, 298, "A"), change(16, DOWN, 298, 290, "A")
    assert net(*moves) == [(16, DOWN, 310, 290)]
    assert net(change(14, DOWN, 310, 298, "A"), change(16, UP, 298, 320, "A")) == [
        (16, UP, 310, 320)
    ]


def test_the_net_change_keeps_when_its_last_price_was_seen_before() -> None:
    back = replace(change(16, UP, 298, 305, "A"), had_it_on=date(2026, 12, 1))
    [told] = net_changes([change(14, DOWN, 310, 298, "A"), back])
    assert (told.kind, told.old_price_cop, told.had_it_on) == (DOWN, 310 * M, date(2026, 12, 1))


def test_each_unit_type_and_the_from_price_go_apart() -> None:
    found = net(change(14, UP, 300, 310), change(14, DOWN, 310, 298, "A"))
    assert found == [(14, DOWN, 310, 298), (14, UP, 300, 310)]


def test_a_new_unit_type_is_new_at_its_last_price() -> None:
    assert net(change(14, K.NEW_UNIT, None, 345, "A"), change(16, UP, 345, 350, "A")) == [
        (16, K.NEW_UNIT, None, 350)
    ]


def test_a_unit_type_sold_after_moving_is_only_sold() -> None:
    sold = change(16, K.UNIT_SOLD, None, 298, "A")
    assert net(change(14, DOWN, 310, 298, "A"), sold) == [(16, K.UNIT_SOLD, None, 298)]


@pytest.mark.parametrize("gone", [K.SOLD_OUT, K.WITHDRAWN])
def test_leaving_is_told_alone_and_leaving_and_returning_not_at_all(gone: ChangeKind) -> None:
    price = change(14, DOWN, 310, 298, "A")
    assert net(price, change(15, gone)) == [(15, gone, None, None)]
    assert net(change(14, gone), change(16, K.BACK)) == []
    assert net(change(14, K.BACK), change(16, gone)) == []
    assert net(change(14, K.BACK)) == [(14, K.BACK, None, None)]


def test_projects_go_by_name_and_only_with_news() -> None:
    news = project_news(
        [
            change(14, K.ON_SALE, slug="velvet"),
            change(14, DOWN, 310, 298, "A", slug="nada"),
            change(15, UP, 298, 310, "A", slug="nada"),
            change(14, K.FIRST_PRICE, None, 280, slug="arista"),
        ]
    )
    assert [n.project for n in news] == ["Arista", "Velvet"]
