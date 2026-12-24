"""The change detector: what is told, what is not, and what waits for the owner (SPEC 17b)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from sobreplano.domain.catalog import SaleStatus
from sobreplano.domain.changes import (
    Change,
    ChangeKind,
    HoldReason,
    ProjectState,
    UnitState,
    detect_changes,
    project_changes,
)
from sobreplano.domain.listings import ProjectStatus, PublicationStatus

YESTERDAY = date(2026, 12, 17)
TODAY = date(2026, 12, 18)


def unit(price: int | None, area: str = "62.00", seen: date = YESTERDAY) -> UnitState:
    status = PublicationStatus.NO_PRICE if price is None else PublicationStatus.CURRENT
    return UnitState(uuid4(), "Tipo A", Decimal(area), status, price, seen if price else None)


def today(old: UnitState, price: int) -> UnitState:
    return replace(old, price_cop=price, priced_on=TODAY)


def sold(old: UnitState) -> UnitState:
    return replace(old, status=PublicationStatus.SOLD)


def state(
    *units: UnitState,
    day: date = YESTERDAY,
    status: ProjectStatus = ProjectStatus.CURRENT,
    sale: SaleStatus = SaleStatus.SELLING,
    own: int | None = None,
) -> ProjectState:
    return ProjectState(
        project_id=uuid4(),
        slug="velvet",
        name="Velvet",
        developer_slug="capital",
        day=day,
        status=status,
        sale_status=sale,
        from_price_cop=own,
        from_priced_on=day if own else None,
        units=units,
    )


def then(
    before: ProjectState,
    *units: UnitState,
    status: ProjectStatus = ProjectStatus.CURRENT,
    sale: SaleStatus = SaleStatus.SELLING,
    own: int | None = None,
) -> ProjectState:
    after = state(*units, day=TODAY, status=status, sale=sale, own=own)
    return replace(after, project_id=before.project_id)


def kinds(changes: list[Change]) -> list[ChangeKind]:
    return [change.kind for change in changes]


@pytest.mark.parametrize(
    ("new", "kind"), [(298_000_000, ChangeKind.PRICE_DOWN), (311_000_000, ChangeKind.PRICE_UP)]
)
def test_a_unit_type_is_compared_with_itself(new: int, kind: ChangeKind) -> None:
    a = unit(310_000_000)
    before = state(a)
    [change] = project_changes(before, then(before, today(a, new)))
    assert (change.kind, change.unit_id) == (kind, a.id)
    assert (change.old_price_cop, change.new_price_cop) == (310_000_000, new)


def test_the_same_price_is_no_change() -> None:
    a = unit(310_000_000)
    before = state(a, own=310_000_000)
    assert project_changes(before, then(before, today(a, 310_000_000), own=310_000_000)) == []


def test_selling_the_cheapest_unit_type_is_not_a_price_rise() -> None:
    cheap, dear = unit(300_000_000, "50.00"), unit(400_000_000, "70.00")
    before = state(cheap, dear, own=300_000_000)
    now = then(before, sold(cheap), today(dear, 400_000_000), own=400_000_000)
    assert kinds(project_changes(before, now)) == [ChangeKind.UNIT_SOLD]


def test_a_cheapest_unit_type_that_loses_its_price_is_not_a_price_rise() -> None:
    cheap, dear = unit(300_000_000, "50.00"), unit(400_000_000, "70.00")
    before = state(cheap, dear, own=300_000_000)
    assert (
        project_changes(before, then(before, cheap, today(dear, 400_000_000), own=400_000_000))
        == []
    )


def test_the_from_price_is_told_when_no_unit_type_has_one() -> None:
    before = state(own=619_800_000)
    [change] = project_changes(before, then(before, own=605_000_000))
    assert (change.kind, change.unit_id) == (ChangeKind.PRICE_DOWN, None)


def test_a_move_shared_by_the_from_price_and_its_unit_type_is_told_once() -> None:
    a = unit(558_700_000)
    before = state(a, own=558_700_000)
    changes = project_changes(before, then(before, today(a, 560_200_000), own=560_200_000))
    assert [c.unit_id for c in changes] == [a.id]


def test_velvet_loses_its_unit_prices_and_gets_a_from_price_without_a_word() -> None:
    a = unit(576_300_000)
    before = state(a)
    retired = replace(a, status=PublicationStatus.NOT_PUBLISHED)
    gone = then(before, retired, status=ProjectStatus.NOT_PUBLISHED)
    assert project_changes(before, gone) == []
    back = replace(
        gone, status=ProjectStatus.CURRENT, from_price_cop=619_800_000, from_priced_on=TODAY
    )
    assert project_changes(gone, back) == []


def test_a_rename_is_not_a_new_unit_type() -> None:
    old, new = unit(260_000_000, "46.00"), unit(260_000_000, "46.00", seen=TODAY)
    before = state(old)
    assert project_changes(before, then(before, old, new)) == []


def test_a_unit_type_of_another_area_is_new() -> None:
    old, new = unit(260_000_000, "46.00"), unit(345_000_000, "71.00", seen=TODAY)
    before = state(old)
    assert kinds(project_changes(before, then(before, old, new))) == [ChangeKind.NEW_UNIT]


def test_the_first_price_is_told_once_with_the_lowest() -> None:
    before = state(status=ProjectStatus.NO_PRICE, sale=SaleStatus.LAUNCH)
    now = then(
        before,
        unit(300_000_000, seen=TODAY),
        unit(280_000_000, "50.00", seen=TODAY),
        sale=SaleStatus.LAUNCH,
    )
    [change] = project_changes(before, now)
    assert (change.kind, change.new_price_cop) == (ChangeKind.FIRST_PRICE, 280_000_000)


def test_a_launch_goes_on_sale() -> None:
    before = state(own=300_000_000, sale=SaleStatus.LAUNCH)
    assert kinds(project_changes(before, then(before, own=300_000_000))) == [ChangeKind.ON_SALE]


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (ProjectStatus.SOLD_OUT, ChangeKind.SOLD_OUT),
        (ProjectStatus.WITHDRAWN, ChangeKind.WITHDRAWN),
    ],
)
def test_leaving_the_catalog_is_told_alone_and_once(
    status: ProjectStatus, kind: ChangeKind
) -> None:
    a = unit(300_000_000)
    before = state(a)
    gone = then(before, sold(a), status=status)
    assert kinds(project_changes(before, gone)) == [kind]
    assert project_changes(gone, gone) == []
    back = then(gone, today(a, 300_000_000))
    assert ChangeKind.BACK in kinds(project_changes(gone, back))


def test_a_project_without_an_earlier_photo_has_no_changes() -> None:
    assert detect_changes({}, [state(unit(300_000_000, seen=TODAY), day=TODAY)]) == []


def moved(old_price: int, new_price: int) -> tuple[ProjectState, ProjectState]:
    a = unit(old_price)
    before = state(a)
    return before, then(before, today(a, new_price))


def detect(pairs: list[tuple[ProjectState, ProjectState]]) -> list[Change]:
    return detect_changes({b.project_id: b for b, _ in pairs}, [n for _, n in pairs])


@pytest.mark.parametrize(("new", "held"), [(125_000_000, None), (126_000_000, HoldReason.BIG_MOVE)])
def test_a_jump_over_25_percent_is_held(new: int, held: HoldReason | None) -> None:
    [change] = detect([moved(100_000_000, new)])
    assert change.held is held


def still() -> tuple[ProjectState, ProjectState]:
    return moved(100_000_000, 100_000_000)


@pytest.mark.parametrize(
    ("repriced", "unchanged", "held"),
    [
        (4, 0, None),  # under the minimum
        (5, 12, None),  # 5 of 17: 29 %
        (5, 11, HoldReason.MANY_REPRICED),  # 5 of 16: 31 %
    ],
)
def test_a_general_repricing_is_held(
    repriced: int, unchanged: int, held: HoldReason | None
) -> None:
    pairs = [moved(100_000_000, 101_000_000) for _ in range(repriced)]
    changes = detect(pairs + [still() for _ in range(unchanged)])
    assert {c.held for c in changes} == {held}


def test_a_suspicious_day_holds_every_change_of_that_developer_only() -> None:
    pairs = [moved(100_000_000, 101_000_000) for _ in range(5)]
    launch = state(own=1_000_000, sale=SaleStatus.LAUNCH)
    pairs.append((launch, then(launch, own=1_000_000)))
    before, after = moved(100_000_000, 101_000_000)
    other = (replace(before, developer_slug="otra"), replace(after, developer_slug="otra"))
    held = {(c.developer_slug, c.kind): c.held for c in detect([*pairs, other])}
    assert held == {
        ("capital", ChangeKind.PRICE_UP): HoldReason.MANY_REPRICED,
        ("capital", ChangeKind.ON_SALE): HoldReason.MANY_REPRICED,
        ("otra", ChangeKind.PRICE_UP): None,
    }


def leaving(kind: ProjectStatus | None) -> tuple[ProjectState, ProjectState]:
    a = unit(300_000_000)
    before = state(a)
    return before, then(before, sold(a), status=kind or ProjectStatus.CURRENT)


def test_three_projects_leaving_or_selling_on_one_day_are_held() -> None:
    three = [leaving(ProjectStatus.SOLD_OUT), leaving(ProjectStatus.WITHDRAWN), leaving(None)]
    assert {c.held for c in detect(three)} == {HoldReason.MANY_LEAVING}
    assert {c.held for c in detect(three[:2])} == {None}


def test_the_ids_of_the_photo_are_the_ones_of_the_change() -> None:
    before, after = moved(100_000_000, 99_000_000)
    [change] = detect([(before, after)])
    assert isinstance(change.unit_id, UUID)
    assert (change.project_id, change.day) == (before.project_id, TODAY)
