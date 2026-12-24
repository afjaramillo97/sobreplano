"""What changed in the catalog from one photo to the next, and what is held back (SPEC 17b).

Pure rules, no I/O. A photo is one ProjectState per project, taken after its developer's run.
A false alert costs more than a missed one, so what is ambiguous is not told, and what looks
like a scraper failure is held until the owner releases it.

A price counts once two good runs in a row have seen it, and it is compared with the last price
told, not with yesterday's: a price that goes and comes back in a day says nothing, and small
moves add up until they are worth telling. "Sold" also needs two runs, and so does its return.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sobreplano.domain.catalog import SaleStatus
from sobreplano.domain.listings import (
    OFF_THE_MARKET,
    ProjectListing,
    ProjectStatus,
    PublicationStatus,
    UnitTypeListing,
)

# A price that moved less than this since the last one told is not told.
MIN_PRICE_MOVE = Decimal("0.005")
# A price that moved more than this since the last one told is held.
MAX_PRICE_MOVE = Decimal("0.25")
# Projects of one developer with a new price on one day: held above this share of the current
# ones, and only from this many.
MAX_REPRICED_SHARE = Decimal("0.30")
MIN_REPRICED_PROJECTS = 5
# Projects of one developer that sold something or left on the same day.
MIN_LEAVING_PROJECTS = 3


class ChangeKind(StrEnum):
    """What can be told about a followed project."""

    PRICE_DOWN = "price_down"
    PRICE_UP = "price_up"
    FIRST_PRICE = "first_price"
    NEW_UNIT = "new_unit"
    UNIT_SOLD = "unit_sold"
    ON_SALE = "on_sale"
    SOLD_OUT = "sold_out"
    WITHDRAWN = "withdrawn"
    BACK = "back"


class HoldReason(StrEnum):
    """Why a change waits for the owner."""

    BIG_MOVE = "big_move"
    MANY_REPRICED = "many_repriced"
    MANY_LEAVING = "many_leaving"


_REPRICED = frozenset({ChangeKind.PRICE_DOWN, ChangeKind.PRICE_UP})
_LEAVING = frozenset({ChangeKind.UNIT_SOLD, ChangeKind.SOLD_OUT, ChangeKind.WITHDRAWN})


@dataclass(frozen=True)
class UnitState:
    """A unit type in a photo; price and day are the last ones observed."""

    id: UUID
    name: str
    area_m2: Decimal | None  # private if known, else built
    status: PublicationStatus
    price_cop: int | None
    priced_on: date | None
    told_price_cop: int | None = None  # the last one told; the first one, if none was yet
    told_sold: bool = False
    refused_price_cop: int | None = None  # held and discarded: never found again


@dataclass(frozen=True)
class ProjectState:
    """A project in the photo of one day, with what has been told of it until then.

    A held change counts as told: it is waiting for the owner, not to be found again.
    """

    project_id: UUID
    slug: str
    name: str
    developer_slug: str
    day: date
    status: ProjectStatus
    sale_status: SaleStatus
    from_price_cop: int | None  # its own "Desde", the last one observed
    from_priced_on: date | None
    units: tuple[UnitState, ...]
    told_from_price_cop: int | None = None
    awaiting_price: bool = False  # its next price is told as the first one
    told_gone: ProjectStatus | None = None  # sold out or withdrawn, once told
    refused_from_price_cop: int | None = None
    refused_gone: ProjectStatus | None = None

    @property
    def lacks_price(self) -> bool:
        """Whether it never had a price, or is a launch without a current one.

        A launch may show a price, take it down and publish the real one months later
        (Reserva de los Bosques): that one is the news, even if it is the same.
        """
        if self.status is ProjectStatus.NO_PRICE:
            return True
        return self.sale_status is SaleStatus.LAUNCH and self.status is ProjectStatus.NOT_PUBLISHED


@dataclass(frozen=True)
class Change:
    """One thing that changed in a project; unit fields only when it is about a unit type."""

    project_id: UUID
    slug: str
    project: str
    developer_slug: str
    day: date
    kind: ChangeKind
    unit_id: UUID | None = None
    unit: str | None = None
    area_m2: Decimal | None = None
    old_price_cop: int | None = None
    new_price_cop: int | None = None
    held: HoldReason | None = None
    # When the new price is one it already had: the last day it was observed before moving away.
    # Read from the price observations with a stored change, never stored with it.
    had_it_on: date | None = None

    @property
    def move(self) -> Decimal | None:
        """The price change as a signed fraction of the old price; None without both prices."""
        if self.old_price_cop is None or self.new_price_cop is None:
            return None
        return Decimal(self.new_price_cop - self.old_price_cop) / self.old_price_cop


def state_of(listing: ProjectListing, day: date) -> ProjectState:
    """The photo of a listing that carries all its unit types, taken on day."""
    return ProjectState(
        project_id=listing.id,
        slug=listing.slug,
        name=listing.name,
        developer_slug=listing.developer_slug,
        day=day,
        status=listing.status,
        sale_status=listing.sale_status,
        from_price_cop=listing.from_price.price_cop if listing.from_price else None,
        from_priced_on=listing.from_price.observed_on if listing.from_price else None,
        units=tuple(_unit_state(unit) for unit in listing.unit_types),
    )


def _unit_state(unit: UnitTypeListing) -> UnitState:
    latest = unit.latest_price
    return UnitState(
        id=unit.id,
        name=unit.name,
        area_m2=unit.private_area_m2 if unit.private_area_m2 is not None else unit.built_area_m2,
        status=unit.status,
        price_cop=latest.price_cop if latest else None,
        priced_on=latest.observed_on if latest else None,
    )


def first_photo(state: ProjectState) -> ProjectState:
    """The photo of a project never seen before: its prices are the ones to compare with."""
    return replace(
        state,
        units=tuple(
            replace(
                unit,
                told_price_cop=unit.price_cop,
                told_sold=unit.status is PublicationStatus.SOLD,
            )
            for unit in state.units
        ),
        told_from_price_cop=state.from_price_cop,
        awaiting_price=state.lacks_price,
        told_gone=state.status if state.status in OFF_THE_MARKET else None,
    )


def project_changes(before: ProjectState, now: ProjectState) -> tuple[list[Change], ProjectState]:
    """What to tell about one project, and today's photo remembering what was told.

    before is the photo of the developer's previous good run. Leaving the catalog is told
    alone, without that day's prices. NOT_PUBLISHED is never told, and neither is the return
    from it: nobody was told it had gone.
    """
    now = _with_memory(before, now)
    if now.status in OFF_THE_MARKET:
        return _leaving(before, now)

    changes: list[Change] = []
    if now.told_gone and before.status is now.status is ProjectStatus.CURRENT:
        changes.append(_change(now, ChangeKind.BACK))
        now = replace(now, told_gone=None)
    if now.refused_gone and before.status is now.status is ProjectStatus.CURRENT:
        now = replace(now, refused_gone=None)
    if before.sale_status is SaleStatus.LAUNCH and now.sale_status is SaleStatus.SELLING:
        changes.append(_change(now, ChangeKind.ON_SALE))
    sold, now = _units_sold(before, now)
    changes.extend(sold)
    if now.awaiting_price:
        first, now = _first_price(before, now)
        return changes + first, now
    units, now = _unit_prices(before, now)
    own, now = _from_price(before, now, units)
    return [*changes, *units, *own], now


def _with_memory(before: ProjectState, now: ProjectState) -> ProjectState:
    known = {unit.id: unit for unit in before.units}
    return replace(
        now,
        units=tuple(
            replace(
                unit,
                told_price_cop=old.told_price_cop,
                told_sold=old.told_sold,
                refused_price_cop=old.refused_price_cop,
            )
            if (old := known.get(unit.id)) is not None
            else unit
            for unit in now.units
        ),
        told_from_price_cop=before.told_from_price_cop,
        awaiting_price=before.awaiting_price or now.lacks_price,
        told_gone=before.told_gone,
        refused_from_price_cop=before.refused_from_price_cop,
        refused_gone=before.refused_gone,
    )


def _leaving(before: ProjectState, now: ProjectState) -> tuple[list[Change], ProjectState]:
    """Sold out, once two runs say so, or withdrawn, which already takes three runs."""
    sold_out = now.status is ProjectStatus.SOLD_OUT
    if now.status in (now.told_gone, now.refused_gone):
        return [], now
    if sold_out and before.status is not now.status:
        return [], now
    kind = ChangeKind.SOLD_OUT if sold_out else ChangeKind.WITHDRAWN
    # Its sold unit types are part of the same news.
    units = tuple(
        replace(u, told_sold=u.told_sold or u.status is PublicationStatus.SOLD) for u in now.units
    )
    return [_change(now, kind)], replace(now, told_gone=now.status, units=units)


def _units_sold(before: ProjectState, now: ProjectState) -> tuple[list[Change], ProjectState]:
    """The unit types two runs in a row call sold; two runs on sale again forget it."""
    was_sold = {unit.id: unit.status is PublicationStatus.SOLD for unit in before.units}
    changes: list[Change] = []
    units: list[UnitState] = []
    for unit in now.units:
        is_sold = unit.status is PublicationStatus.SOLD
        if was_sold.get(unit.id) is is_sold and unit.told_sold is not is_sold:
            if is_sold:
                changes.append(_unit_change(now, unit, ChangeKind.UNIT_SOLD))
            unit = replace(unit, told_sold=is_sold)
        units.append(unit)
    return changes, replace(now, units=tuple(units))


def _confirmed_units(before: ProjectState, now: ProjectState) -> set[UUID]:
    """The unit types on sale whose price this run and the one before saw, the same."""
    known = {unit.id: unit for unit in before.units}
    return {
        unit.id
        for unit in now.units
        if unit.price_cop is not None
        and unit.priced_on == now.day
        and unit.price_cop != unit.refused_price_cop
        and unit.status is not PublicationStatus.SOLD
        and (old := known.get(unit.id)) is not None
        and (old.price_cop, old.priced_on) == (unit.price_cop, before.day)
    }


def _from_price_confirmed(before: ProjectState, now: ProjectState) -> bool:
    return (
        now.from_price_cop is not None
        and now.from_price_cop == before.from_price_cop
        and now.from_price_cop != now.refused_from_price_cop
        and (before.from_priced_on, now.from_priced_on) == (before.day, now.day)
    )


def _first_price(before: ProjectState, now: ProjectState) -> tuple[list[Change], ProjectState]:
    """The lowest confirmed price of a project that was waiting for one."""
    confirmed = _confirmed_units(before, now)
    prices = [u.price_cop for u in now.units if u.id in confirmed and u.price_cop is not None]
    own = now.from_price_cop if _from_price_confirmed(before, now) else None
    if own is not None:
        prices.append(own)
    if not prices:
        return [], now
    now = replace(
        now,
        units=tuple(
            replace(u, told_price_cop=u.price_cop) if u.id in confirmed else u for u in now.units
        ),
        told_from_price_cop=own if own is not None else now.told_from_price_cop,
        awaiting_price=False,
    )
    return [_change(now, ChangeKind.FIRST_PRICE, new_price_cop=min(prices))], now


def _unit_prices(before: ProjectState, now: ProjectState) -> tuple[list[Change], ProjectState]:
    """Each unit type against itself: its confirmed price, or that it is new."""
    confirmed = _confirmed_units(before, now)
    changes: list[Change] = []
    units: list[UnitState] = []
    for unit in now.units:
        told, price = unit.told_price_cop, unit.price_cop
        if (
            unit.id not in confirmed
            or price is None
            or (told is not None and is_tiny_move(told, price))
        ):
            units.append(unit)
            continue
        if told is not None:
            kind = price_kind(told, price)
            changes.append(_unit_change(now, unit, kind, old_price_cop=told))
        elif not _is_rename(unit, before, now):
            changes.append(_unit_change(now, unit, ChangeKind.NEW_UNIT))
        units.append(replace(unit, told_price_cop=price))
    return changes, replace(now, units=tuple(units))


def is_tiny_move(told: int, price: int) -> bool:
    """Whether a price is too close to the last one told to say anything."""
    return abs(Decimal(price - told) / told) < MIN_PRICE_MOVE


def _is_rename(unit: UnitState, before: ProjectState, now: ProjectState) -> bool:
    """Whether a unit type of the same area stopped being seen just as this one appeared.

    Developers rename their unit types (Verdeventura, 2026-12-03), and with several of one
    area the scraper cannot tell which is which.
    """
    seen_today = {u.id for u in now.units if u.priced_on == now.day}
    return any(
        old.status is PublicationStatus.CURRENT
        and old.area_m2 == unit.area_m2
        and old.id not in seen_today
        for old in before.units
    )


def _from_price(
    before: ProjectState, now: ProjectState, units: Sequence[Change]
) -> tuple[list[Change], ProjectState]:
    """The project's own "Desde" against itself, when no unit type explains the move.

    It follows the cheapest home: it rises when that one is sold, which is not a price rise,
    and it moves with a unit type whose own change is already told. Its first sight in a
    project that already had prices is no change either (Velvet).
    """
    told, new = now.told_from_price_cop, now.from_price_cop
    if new is None or not _from_price_confirmed(before, now):
        return [], now
    if told is not None and is_tiny_move(told, new):
        return [], now
    seen = replace(now, told_from_price_cop=new)
    if told is None or _explained(told, new, now, units):
        return [], seen
    change = _change(now, price_kind(told, new), old_price_cop=told, new_price_cop=new)
    return [change], seen


def _explained(told: int, new: int, now: ProjectState, units: Sequence[Change]) -> bool:
    kind = price_kind(told, new)
    if any(change.kind is kind or change.new_price_cop == new for change in units):
        return True
    return kind is ChangeKind.PRICE_UP and any(
        unit.price_cop is not None
        and is_tiny_move(told, unit.price_cop)
        and (unit.status is PublicationStatus.SOLD or unit.priced_on != now.day)
        for unit in now.units
    )


def price_kind(old: int, new: int) -> ChangeKind:
    return ChangeKind.PRICE_DOWN if new < old else ChangeKind.PRICE_UP


def _change(
    now: ProjectState,
    kind: ChangeKind,
    *,
    old_price_cop: int | None = None,
    new_price_cop: int | None = None,
) -> Change:
    return Change(
        project_id=now.project_id,
        slug=now.slug,
        project=now.name,
        developer_slug=now.developer_slug,
        day=now.day,
        kind=kind,
        old_price_cop=old_price_cop,
        new_price_cop=new_price_cop,
    )


def _unit_change(
    now: ProjectState, unit: UnitState, kind: ChangeKind, *, old_price_cop: int | None = None
) -> Change:
    return replace(
        _change(now, kind, old_price_cop=old_price_cop, new_price_cop=unit.price_cop),
        unit_id=unit.id,
        unit=unit.name,
        area_m2=unit.area_m2,
    )


@dataclass(frozen=True)
class Detection:
    """What one run changed, and the photos to compare the next one with."""

    changes: list[Change]
    photo: list[ProjectState]


def detect_changes(before: Mapping[UUID, ProjectState], now: Iterable[ProjectState]) -> Detection:
    """Every change since the last photo, the suspicious ones already held.

    Pass only the projects of developers whose run succeeded today, and keep the photo: it
    remembers what was told. A project without an earlier photo has no changes: nobody could
    follow it yet.
    """
    changes: list[Change] = []
    photo: list[ProjectState] = []
    current: dict[str, int] = defaultdict(int)
    for state in now:
        current[state.developer_slug] += state.status is ProjectStatus.CURRENT
        old = before.get(state.project_id)
        if old is None:
            photo.append(first_photo(state))
            continue
        found, remembered = project_changes(old, state)
        changes += found
        photo.append(remembered)
    return Detection(hold_suspicious(changes, current), photo)


def discard(state: ProjectState, change: Change) -> ProjectState:
    """The photo once the owner refuses to tell a held change: as if it had never been found.

    The earlier price is again the one to compare with, so when a scraper failure ends nothing is
    told either. The refused price is remembered, or every run would find it again.
    """
    kind = change.kind
    if kind in (ChangeKind.SOLD_OUT, ChangeKind.WITHDRAWN):
        return replace(state, refused_gone=state.told_gone, told_gone=None)
    if kind is ChangeKind.FIRST_PRICE:
        return replace(
            state,
            awaiting_price=True,
            refused_from_price_cop=state.told_from_price_cop,
            units=tuple(replace(u, refused_price_cop=u.told_price_cop) for u in state.units),
        )
    if kind not in (*_REPRICED, ChangeKind.NEW_UNIT):
        return state  # on sale, back and a sold unit type are not compared with a price
    if change.unit_id is None:
        return replace(
            state,
            told_from_price_cop=change.old_price_cop,
            refused_from_price_cop=change.new_price_cop,
        )
    return replace(
        state,
        units=tuple(
            replace(
                unit, told_price_cop=change.old_price_cop, refused_price_cop=change.new_price_cop
            )
            if unit.id == change.unit_id
            else unit
            for unit in state.units
        ),
    )


def as_told(listing: ProjectListing, state: ProjectState) -> ProjectListing:
    """The listing with the prices already told, for the searches people saved.

    A search is then as careful as the detector: a price of one day puts no project in range, and
    a unit type called sold on one day takes none out. A price nobody has been told of yet counts
    as none.
    """
    known = {unit.id: unit for unit in state.units}
    units = [_unit_as_told(unit, known.get(unit.id)) for unit in listing.unit_types]
    own = listing.from_price
    if own is not None:
        price = state.told_from_price_cop
        own = None if price is None else replace(own, price_cop=price)
    return replace(listing, unit_types=units, from_price=own)


def _unit_as_told(unit: UnitTypeListing, state: UnitState | None) -> UnitTypeListing:
    if unit.latest_price is None or state is None or state.told_price_cop is None:
        return replace(unit, latest_price=None)
    misread = unit.status is PublicationStatus.SOLD and not state.told_sold
    return replace(
        unit,
        latest_price=replace(unit.latest_price, price_cop=state.told_price_cop),
        status=PublicationStatus.CURRENT if misread else unit.status,
    )


def hold_suspicious(changes: Sequence[Change], current_projects: Mapping[str, int]) -> list[Change]:
    """Mark what must wait for the owner; current_projects is how many each developer has.

    When too many projects of a developer change at once, every change of that developer that
    day is held, whatever its kind: a new page format breaks all of them together.
    """
    by_developer: dict[str, list[Change]] = defaultdict(list)
    for change in changes:
        by_developer[change.developer_slug].append(change)
    whole_day = {
        slug: _mass_reason(day, current_projects.get(slug, 0)) for slug, day in by_developer.items()
    }
    return [
        replace(change, held=whole_day[change.developer_slug] or _own_reason(change))
        for change in changes
    ]


def _mass_reason(changes: Sequence[Change], current: int) -> HoldReason | None:
    repriced = len({c.project_id for c in changes if c.kind in _REPRICED})
    if repriced >= MIN_REPRICED_PROJECTS and repriced > MAX_REPRICED_SHARE * current:
        return HoldReason.MANY_REPRICED
    if len({c.project_id for c in changes if c.kind in _LEAVING}) >= MIN_LEAVING_PROJECTS:
        return HoldReason.MANY_LEAVING
    return None


def _own_reason(change: Change) -> HoldReason | None:
    move = change.move
    return HoldReason.BIG_MOVE if move is not None and abs(move) > MAX_PRICE_MOVE else None
