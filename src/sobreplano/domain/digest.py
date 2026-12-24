"""What one email tells: the net changes of each project, and what each search found (SPEC 17b).

An email may cover several days: a price that fell and came back in between is not told.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from sobreplano.domain.changes import Change, ChangeKind, is_tiny_move, price_kind

_PRICES = frozenset({ChangeKind.PRICE_DOWN, ChangeKind.PRICE_UP})
_GONE = frozenset({ChangeKind.SOLD_OUT, ChangeKind.WITHDRAWN})
_ORDER = (
    ChangeKind.BACK,
    ChangeKind.ON_SALE,
    ChangeKind.FIRST_PRICE,
    ChangeKind.PRICE_DOWN,
    ChangeKind.PRICE_UP,
    ChangeKind.NEW_UNIT,
    ChangeKind.UNIT_SOLD,
)


@dataclass(frozen=True)
class ProjectNews:
    """What changed in one project."""

    slug: str
    project: str
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class FoundProject:
    """A project a search has started to find, with its lowest current price."""

    slug: str
    project: str
    from_price_cop: int | None
    seen_on: date | None


@dataclass(frozen=True)
class SearchNews:
    """The projects one saved search has started to find."""

    name: str
    projects: tuple[FoundProject, ...]


@dataclass(frozen=True)
class Digest:
    """The content of one email."""

    projects: tuple[ProjectNews, ...] = ()
    searches: tuple[SearchNews, ...] = ()

    @property
    def is_empty(self) -> bool:
        """Whether there is nothing to send."""
        return not self.projects and not self.searches


def project_news(changes: Iterable[Change]) -> tuple[ProjectNews, ...]:
    """The net changes of each project, by name; nothing for one that ended as it was."""
    by_project: dict[UUID, list[Change]] = defaultdict(list)
    for change in changes:
        by_project[change.project_id].append(change)
    news = [
        ProjectNews(own[0].slug, own[0].project, net)
        for own in by_project.values()
        if (net := net_changes(own))
    ]
    return tuple(sorted(news, key=lambda item: item.project))


def net_changes(changes: Sequence[Change]) -> tuple[Change, ...]:
    """The changes of one project, from its first day to its last, as one step.

    A project that left is told alone: its earlier prices no longer matter.
    """
    ordered = sorted(changes, key=lambda change: change.day)
    status = _net_status([c for c in ordered if c.kind in _GONE or c.kind is ChangeKind.BACK])
    if status is not None and status.kind in _GONE:
        return (status,)
    kept: list[Change] = [] if status is None else [status]
    by_unit: dict[UUID | None, list[Change]] = defaultdict(list)
    for change in ordered:
        if change.kind in (ChangeKind.ON_SALE, ChangeKind.FIRST_PRICE):
            kept.append(change)
        elif change.kind in _PRICES or change.unit_id is not None:
            by_unit[change.unit_id].append(change)
    kept += [net for own in by_unit.values() if (net := _net_unit(own)) is not None]
    return tuple(sorted(kept, key=lambda c: (_ORDER.index(c.kind), c.area_m2 or 0, c.unit or "")))


def _net_status(changes: Sequence[Change]) -> Change | None:
    if not changes:
        return None
    was_gone = changes[0].kind is ChangeKind.BACK
    is_gone = changes[-1].kind is not ChangeKind.BACK
    return None if was_gone is is_gone else changes[-1]


def _net_unit(changes: Sequence[Change]) -> Change | None:
    """One unit type, or the project's own "Desde": the last word, against the first price.

    The last change already knows whether its price is one that came back (had_it_on).
    """
    first, last = changes[0], changes[-1]
    if last.kind is ChangeKind.UNIT_SOLD:
        return last
    if first.kind is ChangeKind.NEW_UNIT:
        return replace(last, kind=ChangeKind.NEW_UNIT, old_price_cop=None)
    old, new = first.old_price_cop, last.new_price_cop
    if old is None or new is None:
        return last
    if is_tiny_move(old, new):
        return None
    return replace(last, kind=price_kind(old, new), old_price_cop=old)
