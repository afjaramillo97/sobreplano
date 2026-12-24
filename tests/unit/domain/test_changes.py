"""The change detector: what is told, what is not, and what waits for the owner (SPEC 17b).

Each test is a sequence of photos, one per good run of the developer.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest

from sobreplano.domain.catalog import Municipality, SaleStatus
from sobreplano.domain.changes import (
    Change,
    ChangeKind,
    HoldReason,
    ProjectState,
    UnitState,
    as_told,
    detect_changes,
    discard,
)
from sobreplano.domain.listings import (
    FromPrice,
    LatestPrice,
    ProjectListing,
    ProjectStatus,
    PublicationStatus,
    UnitTypeListing,
)
from sobreplano.domain.pricing import ObservationSource

DAY_1 = date(2026, 12, 13)
M = 1_000_000
UP, DOWN = ChangeKind.PRICE_UP, ChangeKind.PRICE_DOWN


def unit(price: float, area: str = "62.00", name: str = "") -> UnitState:
    """A unit type seen that day; its area names it, so it is the same one in every photo."""
    return UnitState(
        id=uuid5(NAMESPACE_URL, name or area),
        name=name or f"Tipo de {area} m²",
        area_m2=Decimal(area),
        status=PublicationStatus.CURRENT,
        price_cop=round(price * M),
        priced_on=None,  # state() sets the day of its photo
    )


def unseen(old: UnitState, day: int, status: PublicationStatus | None = None) -> UnitState:
    """A unit type that day's page did not price: it keeps the price of that earlier photo."""
    seen_on = DAY_1 + timedelta(days=day - 1)
    return replace(old, priced_on=seen_on, status=status or PublicationStatus.CURRENT)


def sold(old: UnitState, day: int) -> UnitState:
    return unseen(old, day, PublicationStatus.SOLD)


def state(
    *units: UnitState,
    status: ProjectStatus = ProjectStatus.CURRENT,
    sale: SaleStatus = SaleStatus.SELLING,
    own: float | None = None,
    slug: str = "ejemplo",
    developer: str = "capital",
) -> ProjectState:
    return ProjectState(
        project_id=uuid5(NAMESPACE_URL, slug),
        slug=slug,
        name=slug.title(),
        developer_slug=developer,
        day=DAY_1,
        status=status,
        sale_status=sale,
        from_price_cop=round(own * M) if own else None,
        from_priced_on=None,
        units=units,
    )


def runs(*days: ProjectState | Sequence[ProjectState], discarding: bool = False) -> list[Change]:
    """Every change of a sequence of good runs, one a day; discarding refuses the held ones."""
    photo: dict[UUID, ProjectState] = {}
    changes: list[Change] = []
    for number, projects in enumerate(days):
        day = DAY_1 + timedelta(days=number)
        states = [projects] if isinstance(projects, ProjectState) else projects
        dated = [
            replace(
                project,
                day=day,
                from_priced_on=day if project.from_price_cop else None,
                units=tuple(replace(u, priced_on=u.priced_on or day) for u in project.units),
            )
            for project in states
        ]
        detection = detect_changes(photo, dated)
        changes += detection.changes
        photo = {project.project_id: project for project in detection.photo}
        for change in detection.changes:
            if discarding and change.held:
                photo[change.project_id] = discard(photo[change.project_id], change)
    return changes


def told(changes: list[Change]) -> list[tuple[int, ChangeKind, float | None, float | None]]:
    """The photo's number, the kind, and the prices in millions."""
    return [
        (
            (c.day - DAY_1).days + 1,
            c.kind,
            c.old_price_cop and c.old_price_cop / M,
            c.new_price_cop and c.new_price_cop / M,
        )
        for c in changes
    ]


# --- Prices: two runs, the last one told, and at least 0.5 % ---------------------------------


def test_a_price_is_told_the_second_run_that_sees_it() -> None:
    a, b = state(unit(310)), state(unit(298))
    assert told(runs(a, b)) == []
    assert told(runs(a, b, b)) == [(3, DOWN, 310, 298)]
    assert told(runs(a, b, b, b)) == [(3, DOWN, 310, 298)]  # once


def test_san_agustin_a_price_of_one_day_says_nothing() -> None:
    # 2026-12-13 to 12-16: 244.3, 208.8, 244.3, 244.3.
    usual = state(unit(244.3, "44.68"), unit(244.3, "44.83"))
    one_day = state(unit(208.8, "44.68"), unit(208.8, "44.83"))
    assert runs(usual, one_day, usual, usual) == []


def test_a_price_is_compared_with_the_last_one_told_not_with_yesterdays() -> None:
    # Tayrona, 2026-12-12 to 12-15: 232.1 lasted one day, so nobody heard of it.
    photos = [state(unit(price)) for price in (257.7, 232.1, 206.3, 206.3)]
    assert told(runs(*photos)) == [(4, DOWN, 257.7, 206.3)]


def test_a_run_that_missed_the_unit_type_breaks_the_pair() -> None:
    a = unit(310)
    b = unit(298)
    missed = state(unseen(b, 2))
    assert told(runs(state(a), state(b), missed, state(b), state(b))) == [(5, DOWN, 310, 298)]


@pytest.mark.parametrize(("new", "found"), [(99.51, []), (99.5, [DOWN]), (100.5, [UP])])
def test_a_move_under_half_a_percent_is_not_told(new: float, found: list[ChangeKind]) -> None:
    moved = state(unit(new))
    assert [c.kind for c in runs(state(unit(100)), moved, moved)] == found


def test_small_moves_add_up_against_the_last_price_told() -> None:
    photos = [state(unit(price)) for price in (100, 100.3, 100.3, 100.6, 100.6)]
    assert told(runs(*photos)) == [(5, UP, 100, 100.6)]


def test_three_rises_of_two_tenths_are_told_once() -> None:
    prices = (100, 100, 100.2, 100.2, 100.4, 100.4, 100.6, 100.6)
    assert told(runs(*(state(unit(price)) for price in prices))) == [(8, UP, 100, 100.6)]


# --- The project's own "Desde" ---------------------------------------------------------------


def test_the_from_price_is_told_when_no_unit_type_has_one() -> None:
    b = state(own=605)
    changes = runs(state(own=619.8), b, b)
    assert told(changes) == [(3, DOWN, 619.8, 605)]
    assert changes[0].unit_id is None


def test_selling_the_cheapest_unit_type_is_not_a_price_rise() -> None:
    cheap, dear = unit(300, "50.00"), unit(400, "70.00")
    after = state(sold(cheap, 1), dear, own=400)
    changes = runs(state(cheap, dear, own=300), after, after, after)
    assert [c.kind for c in changes] == [ChangeKind.UNIT_SOLD]


def test_a_cheapest_unit_type_that_loses_its_price_is_not_a_price_rise() -> None:
    cheap, dear = unit(300, "50.00"), unit(400, "70.00")
    after = state(unseen(cheap, 1), dear, own=400)
    assert runs(state(cheap, dear, own=300), after, after, after) == []


def test_a_move_shared_by_the_from_price_and_its_unit_type_is_told_once() -> None:
    after = state(unit(570), own=570)
    changes = runs(state(unit(558.7), own=558.7), after, after, after)
    assert [c.unit for c in changes] == ["Tipo de 62.00 m²"]


def test_velvet_loses_its_unit_prices_and_gets_a_from_price_without_a_word() -> None:
    a = unit(576.3)
    old = unseen(a, 1, PublicationStatus.NOT_PUBLISHED)
    gone = state(old, status=ProjectStatus.NOT_PUBLISHED)
    back = state(old, own=619.8)
    assert runs(state(a), gone, gone, back, back, back) == []


# --- Unit types ------------------------------------------------------------------------------


def test_a_unit_type_of_another_area_is_new_once_two_runs_see_it() -> None:
    old, new = unit(260, "46.00"), unit(345, "71.00")
    both = state(old, new)
    assert told(runs(state(old), both)) == []
    assert told(runs(state(old), both, both, both)) == [(3, ChangeKind.NEW_UNIT, None, 345)]


def test_a_rename_is_never_a_new_unit_type() -> None:
    old = unit(260, "46.00", "Tipo A y B")
    new = unit(260, "46.00", "Tipo A")
    after = state(unseen(old, 1), new)
    later = state(unseen(old, 1, PublicationStatus.NOT_PUBLISHED), new)
    assert runs(state(old), after, after, later, later) == []


# --- First price -----------------------------------------------------------------------------


def test_the_first_price_is_the_lowest_and_is_told_once() -> None:
    empty = state(status=ProjectStatus.NO_PRICE)
    priced = state(unit(300), unit(280, "50.00"))
    assert told(runs(empty, priced, priced, priced)) == [(3, ChangeKind.FIRST_PRICE, None, 280)]


def test_a_first_price_of_one_day_waits_for_the_next_one() -> None:
    # Puerto Vallarta: priced on 2026-12-17 only, and again from the 22nd.
    empty = state(status=ProjectStatus.NO_PRICE)
    a = unit(267.2)
    one_day = state(a)
    gone = state(unseen(a, 2, PublicationStatus.NOT_PUBLISHED), status=ProjectStatus.NOT_PUBLISHED)
    own = state(*gone.units, own=267.2)
    changes = runs(empty, one_day, gone, own, own)
    assert told(changes) == [(5, ChangeKind.FIRST_PRICE, None, 267.2)]


@pytest.mark.parametrize("price", [2905.2, 3100])
def test_reserva_de_los_bosques_a_launch_that_publishes_again_has_a_first_price(
    price: float,
) -> None:
    # Priced until 2026-12-03, then "Lanzamiento" without a price.
    a = unit(2905.2, "181.00")
    launch = SaleStatus.LAUNCH
    before = state(a, sale=launch)
    waiting = state(
        unseen(a, 1, PublicationStatus.NOT_PUBLISHED),
        status=ProjectStatus.NOT_PUBLISHED,
        sale=launch,
    )
    again = state(unit(price, "181.00"), sale=launch)
    changes = runs(before, waiting, waiting, again, again, again)
    assert told(changes) == [(5, ChangeKind.FIRST_PRICE, None, price)]


def test_a_project_on_sale_that_publishes_the_same_price_again_says_nothing() -> None:
    a = unit(300)
    gone = state(unseen(a, 1, PublicationStatus.NOT_PUBLISHED), status=ProjectStatus.NOT_PUBLISHED)
    assert runs(state(a), gone, state(a), state(a)) == []


# --- The project's status --------------------------------------------------------------------


def test_a_launch_goes_on_sale() -> None:
    changes = runs(state(unit(300), sale=SaleStatus.LAUNCH), state(unit(300)), state(unit(300)))
    assert told(changes) == [(2, ChangeKind.ON_SALE, None, None)]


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
    a = unit(300)
    gone = state(sold(a, 1), status=status)
    changes = runs(state(a), gone, gone, gone, state(a), state(a), state(a))
    # Withdrawn already took three runs without it.
    first = 3 if kind is ChangeKind.SOLD_OUT else 2
    assert told(changes) == [(first, kind, None, None), (6, ChangeKind.BACK, None, None)]


def test_a_project_misread_as_sold_or_on_sale_for_one_day_says_nothing() -> None:
    a = unit(300)
    on_sale, sold_out = state(a), state(sold(a, 1), status=ProjectStatus.SOLD_OUT)
    assert runs(on_sale, sold_out, on_sale, on_sale) == []
    assert runs(sold_out, on_sale, sold_out, sold_out) == []


def test_a_unit_type_is_sold_once_two_runs_say_so() -> None:
    a, b = unit(300, "50.00"), unit(400, "70.00")
    both, one = state(a, b), state(sold(a, 1), b)
    assert runs(both, one, both, both) == []
    assert told(runs(both, one, one, one)) == [(3, ChangeKind.UNIT_SOLD, None, 300)]


def test_a_project_without_an_earlier_photo_has_no_changes() -> None:
    assert runs(state(unit(300))) == []


# --- Held ------------------------------------------------------------------------------------


def repriced(prices: Sequence[float], new: float, developer: str = "capital") -> list[Change]:
    """Two runs of a new price for the first projects, among others that keep theirs."""
    before = [state(unit(100), slug=f"p{i}", developer=developer) for i in range(len(prices))]
    after = [
        state(unit(new if price else 100), slug=f"p{i}", developer=developer)
        for i, price in enumerate(prices)
    ]
    return runs(before, after, after)


@pytest.mark.parametrize(("new", "held"), [(125, None), (126, HoldReason.BIG_MOVE)])
def test_a_jump_over_25_percent_is_held(new: float, held: HoldReason | None) -> None:
    [change] = repriced([1], new)
    assert change.held is held


def test_a_held_change_is_found_once() -> None:
    a, b = state(unit(100)), state(unit(126))
    assert [c.held for c in runs(a, b, b, b, b)] == [HoldReason.BIG_MOVE]


@pytest.mark.parametrize(
    ("moved", "still", "held"),
    [
        (4, 0, None),  # under the minimum
        (5, 12, None),  # 5 of 17: 29 %
        (5, 11, HoldReason.MANY_REPRICED),  # 5 of 16: 31 %
    ],
)
def test_a_general_repricing_is_held(moved: int, still: int, held: HoldReason | None) -> None:
    changes = repriced([1] * moved + [0] * still, 101)
    assert len(changes) == moved
    assert {c.held for c in changes} == {held}


def test_a_suspicious_day_holds_every_change_of_that_developer_only() -> None:
    def day(price: float, sale: SaleStatus) -> list[ProjectState]:
        many = [state(unit(price), slug=f"p{i}") for i in range(5)]
        launch = state(unit(100), slug="launch", sale=sale)
        return [*many, launch, state(unit(price), slug="otro", developer="otra")]

    launch, selling = SaleStatus.LAUNCH, SaleStatus.SELLING
    changes = runs(day(100, launch), day(101, launch), day(101, selling))
    assert {(c.developer_slug, c.kind): c.held for c in changes} == {
        ("capital", UP): HoldReason.MANY_REPRICED,
        ("capital", ChangeKind.ON_SALE): HoldReason.MANY_REPRICED,
        ("otra", UP): None,
    }


@pytest.mark.parametrize(("leaving", "held"), [(2, None), (3, HoldReason.MANY_LEAVING)])
def test_three_projects_leaving_or_selling_on_one_day_are_held(
    leaving: int, held: HoldReason | None
) -> None:
    a = unit(300)
    statuses = [ProjectStatus.SOLD_OUT, ProjectStatus.SOLD_OUT, ProjectStatus.CURRENT][-leaving:]
    before = [state(a, slug=f"p{i}") for i in range(leaving)]
    after = [state(sold(a, 1), slug=f"p{i}", status=s) for i, s in enumerate(statuses)]
    changes = runs(before, after, after)
    assert len(changes) == leaving
    assert {c.held for c in changes} == {held}


# --- Discarded by the owner ------------------------------------------------------------------


def test_a_discarded_price_is_not_found_again_and_neither_is_its_end() -> None:
    a, wrong = state(unit(100)), state(unit(30))
    assert len(runs(a, wrong, wrong, wrong, wrong, a, a, a, discarding=True)) == 1


def test_after_a_discarded_price_the_next_one_is_compared_with_the_earlier() -> None:
    a, wrong, b = state(unit(100)), state(unit(30)), state(unit(98))
    changes = runs(a, wrong, wrong, b, b, discarding=True)
    assert told(changes)[1:] == [(5, DOWN, 100, 98)]


def test_a_discarded_from_price_is_not_found_again() -> None:
    a, wrong = state(own=100), state(own=30)
    assert len(runs(a, wrong, wrong, wrong, a, a, discarding=True)) == 1


def test_discarded_sales_are_not_told_again_nor_is_their_return() -> None:
    a = unit(300)
    before = [state(a, slug=f"p{i}") for i in range(3)]
    gone = [state(sold(a, 1), slug=f"p{i}", status=ProjectStatus.SOLD_OUT) for i in range(3)]
    changes = runs(before, gone, gone, gone, before, before, before, discarding=True)
    assert [c.kind for c in changes] == [ChangeKind.SOLD_OUT] * 3
    # A real sale later is told.
    later = runs(before, gone, gone, before, before, gone, gone, discarding=True)
    assert len(later) == 6


def test_a_discarded_first_price_waits_for_another() -> None:
    empty = [state(status=ProjectStatus.NO_PRICE, slug="p")]
    others = [state(unit(100), slug=f"o{i}") for i in range(5)]
    moved = [state(unit(101), slug=f"o{i}") for i in range(5)]
    wrong = [state(unit(28), slug="p"), *moved]
    right = [state(unit(280), slug="p"), *moved]
    changes = runs([*empty, *others], wrong, wrong, wrong, right, right, discarding=True)
    firsts = [c for c in changes if c.kind is ChangeKind.FIRST_PRICE]
    assert [(c.new_price_cop, c.held is None) for c in firsts] == [(28 * M, False), (280 * M, True)]


# --- What the saved searches see -------------------------------------------------------------


def test_a_search_sees_the_prices_told_and_not_todays() -> None:
    today = date(2026, 12, 14)
    a = replace(unit(208.8), priced_on=today, told_price_cop=244_300_000)
    b = replace(unit(150, "40.00"), priced_on=today)  # new: nobody was told of it yet
    listing = ProjectListing(
        id=uuid5(NAMESPACE_URL, "p"),
        slug="p",
        name="P",
        developer_name="Capital",
        developer_slug="capital",
        municipality=Municipality.BELLO,
        neighborhood=None,
        location=None,
        source_url="https://example.com/p",
        unit_types=[
            UnitTypeListing(
                id=u.id,
                name=u.name,
                private_area_m2=u.area_m2,
                built_area_m2=None,
                bedrooms=2,
                bathrooms=2,
                latest_price=LatestPrice(u.price_cop or 0, today, ObservationSource.SCRAPER),
                first_price=None,
                status=u.status,
            )
            for u in (a, b)
        ],
        from_price=FromPrice(150 * M, today, current=True),
    )
    seen = as_told(listing, replace(state(a, b), told_from_price_cop=244_300_000))
    assert [u.latest_price and u.latest_price.price_cop for u in seen.unit_types] == [
        244_300_000,
        None,
    ]
    assert seen.from_price is not None and seen.from_price.price_cop == 244_300_000
