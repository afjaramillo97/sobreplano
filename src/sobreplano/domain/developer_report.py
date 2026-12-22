"""What a developer's monthly report says (SPEC 16): views, clicks and its catalog's facts."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.events import EventKind

# The clicks that take the person to the developer: its site, its chat or its tour. A plan or a
# video opens on our page, and a link from the advisor leads to it.
TOWARDS_DEVELOPER = (EventKind.SITE, EventKind.WHATSAPP, EventKind.TOUR)
_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")


@dataclass(frozen=True)
class Month:
    """A calendar month: days from start up to, not including, end."""

    start: date

    @classmethod
    def parse(cls, text: str) -> "Month":
        """The month written as "2027-01".

        Raises:
            DomainValidationError: if it is not a month written that way.
        """
        match = _MONTH.fullmatch(text)
        if match is None or match[1] == "0000":
            raise DomainValidationError(f"month must be YYYY-MM, got {text!r}")
        return cls(date(int(match[1]), int(match[2]), 1))

    @classmethod
    def before(cls, day: date) -> "Month":
        """The last whole month before the one of this day."""
        return cls(day.replace(day=1)).previous

    @property
    def end(self) -> date:
        """The first day of the next month."""
        return (self.start + timedelta(days=31)).replace(day=1)

    @property
    def previous(self) -> "Month":
        """The month before this one."""
        return Month((self.start - timedelta(days=1)).replace(day=1))

    def __str__(self) -> str:
        return f"{self.start:%Y-%m}"


@dataclass(frozen=True)
class ProjectActivity:
    """The totals of one project in the month and in the one before."""

    slug: str
    name: str
    counts: Mapping[EventKind, int]
    previous: Mapping[EventKind, int] = field(default_factory=dict[EventKind, int])

    @property
    def clicks_out(self) -> int:
        """Clicks of the month that lead to the developer."""
        return sum(self.counts.get(kind, 0) for kind in TOWARDS_DEVELOPER)


@dataclass(frozen=True)
class PriceChange:
    """A price that differs from the one seen before it; unit_type None: the project's own."""

    project: str
    unit_type: str | None
    observed_on: date
    before_cop: int
    after_cop: int


@dataclass(frozen=True)
class DeveloperReport:
    """One developer's month."""

    slug: str
    name: str
    month: Month
    # Every project with an event in the month or the one before.
    projects: list[ProjectActivity]
    # False in the first month counted: there is nothing to compare with.
    has_previous: bool
    listed_projects: int
    observed_prices: int
    price_changes: list[PriceChange]

    def total(self, kind: EventKind) -> int:
        """The month's total of a kind over every project."""
        return sum(project.counts.get(kind, 0) for project in self.projects)

    def previous_total(self, kind: EventKind) -> int:
        """The previous month's total of a kind over every project."""
        return sum(project.previous.get(kind, 0) for project in self.projects)

    @property
    def clicks_out(self) -> int:
        """Clicks of the month that lead to the developer, over every project."""
        return sum(project.clicks_out for project in self.projects)

    def top(self, limit: int = 5) -> list[ProjectActivity]:
        """The projects with the most clicks towards the developer; none without a click."""
        ranked = sorted(self.projects, key=lambda project: (-project.clicks_out, project.name))
        return [project for project in ranked if project.clicks_out > 0][:limit]
