"""What changed in the catalog from one photo to the next, and what is held back (SPEC 17b).

Pure rules, no I/O. A photo is one ProjectState per project, taken after its developer's run.
A false alert costs more than a missed one, so what is ambiguous is not told, and what looks
like a scraper failure is held until the owner releases it.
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

# A price that moves more than this from one photo to the next is held.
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


@dataclass(frozen=True)
class ProjectState:
    """A project in the photo of one day."""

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

    @property
    def has_had_price(self) -> bool:
        """Whether any price of it was ever observed, of a unit type or its own."""
        return self.from_price_cop is not None or any(u.price_cop is not None for u in self.units)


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


def project_changes(before: ProjectState, now: ProjectState) -> list[Change]:
    """What to tell about one project between two photos; empty when nothing is certain.

    Leaving the catalog is told alone, without the prices of that day. NOT_PUBLISHED is never
    told, and neither is the return from it: nobody was told it had gone.
    """
    if now.status in OFF_THE_MARKET:
        if now.status is before.status:
            return []
        gone = now.status is ProjectStatus.SOLD_OUT
        return [_change(now, ChangeKind.SOLD_OUT if gone else ChangeKind.WITHDRAWN)]

    changes: list[Change] = []
    if before.status in OFF_THE_MARKET and now.status is ProjectStatus.CURRENT:
        changes.append(_change(now, ChangeKind.BACK))
    if before.sale_status is SaleStatus.LAUNCH and now.sale_status is SaleStatus.SELLING:
        changes.append(_change(now, ChangeKind.ON_SALE))
    if not before.has_had_price:
        first = _lowest_price(now)
        if first is not None:
            changes.append(_change(now, ChangeKind.FIRST_PRICE, new_price_cop=first))
        return changes
    units = _unit_changes(before, now)
    return [*changes, *units, *_from_price_change(before, now, units)]


def _lowest_price(state: ProjectState) -> int | None:
    prices = [u.price_cop for u in state.units if u.price_cop is not None]
    if state.from_price_cop is not None:
        prices.append(state.from_price_cop)
    return min(prices, default=None)


def _unit_changes(before: ProjectState, now: ProjectState) -> list[Change]:
    """Each unit type against itself: its price, its sale, or that it is new."""
    known = {unit.id: unit for unit in before.units}
    changes: list[Change] = []
    for unit in now.units:
        old = known.get(unit.id)
        if unit.status is PublicationStatus.SOLD:
            if old is not None and old.status is not PublicationStatus.SOLD:
                changes.append(_unit_change(now, unit, ChangeKind.UNIT_SOLD))
        elif unit.price_cop is None or unit.priced_on != now.day:
            continue  # not seen today: nothing to compare
        elif old is None or old.price_cop is None:
            if not _is_rename(unit, before, now):
                changes.append(_unit_change(now, unit, ChangeKind.NEW_UNIT))
        elif unit.price_cop != old.price_cop:
            kind = _direction(old.price_cop, unit.price_cop)
            changes.append(_unit_change(now, unit, kind, old_price_cop=old.price_cop))
    return changes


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


def _from_price_change(
    before: ProjectState, now: ProjectState, units: Sequence[Change]
) -> list[Change]:
    """The project's own "Desde" against itself, when no unit type explains the move.

    It follows the cheapest home: it rises when that one is sold, which is not a price rise,
    and it moves with a unit type whose own change is already told.
    """
    old, new = before.from_price_cop, now.from_price_cop
    if old is None or new is None or old == new or now.from_priced_on != now.day:
        return []
    kind = _direction(old, new)
    if any(change.kind is kind or change.new_price_cop == new for change in units):
        return []
    if kind is ChangeKind.PRICE_UP:
        seen_today = {
            u.id
            for u in now.units
            if u.priced_on == now.day and u.status is not PublicationStatus.SOLD
        }
        if any(
            u.status is PublicationStatus.CURRENT and u.price_cop == old and u.id not in seen_today
            for u in before.units
        ):
            return []
    return [_change(now, kind, old_price_cop=old, new_price_cop=new)]


def _direction(old: int, new: int) -> ChangeKind:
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


def detect_changes(
    before: Mapping[UUID, ProjectState], now: Iterable[ProjectState]
) -> list[Change]:
    """Every change between the last photo and today's, the suspicious ones already held.

    Pass only the projects of developers whose run succeeded today. A project without an
    earlier photo has no changes: nobody could follow it yet.
    """
    states = list(now)
    changes = [
        change
        for state in states
        if (old := before.get(state.project_id)) is not None
        for change in project_changes(old, state)
    ]
    current: dict[str, int] = defaultdict(int)
    for state in states:
        current[state.developer_slug] += state.status is ProjectStatus.CURRENT
    return hold_suspicious(changes, current)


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
