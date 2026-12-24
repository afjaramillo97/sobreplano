"""A project's whole price history, and how its listing stood on any past day (SPEC 17b)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from sobreplano.domain.listings import (
    FromPrice,
    LatestPrice,
    PricePoint,
    ProjectListing,
    UnitTypeListing,
    is_withdrawn,
    unit_type_status,
)


@dataclass(frozen=True)
class ProjectHistory:
    """A project as listed today, with every price observed and the days that date its states."""

    listing: ProjectListing
    created_on: date
    last_listed_on: date | None
    unit_prices: Mapping[UUID, Sequence[PricePoint]]  # by unit type, oldest first
    sold_on: Mapping[UUID, date]
    from_prices: Sequence[tuple[date, int]]  # oldest first

    @property
    def price_days(self) -> set[date]:
        """Every day with a price of this project."""
        units = {point.observed_on for points in self.unit_prices.values() for point in points}
        return units | {day for day, _ in self.from_prices}

    def on(self, day: date, price_cutoff: date | None, run_cutoff: date | None) -> ProjectListing:
        """The listing as it stood that day, by the API's own status rules.

        The sale status is today's on every day: before 2026-12-22 it was not stored.
        """
        units = [
            unit
            for today in self.listing.unit_types
            if (unit := self._unit_on(today, day, price_cutoff)) is not None
        ]
        own = [(seen, price) for seen, price in self.from_prices if seen <= day]
        from_price = None
        if own:
            seen, price = own[-1]
            from_price = FromPrice(price, seen, price_cutoff is None or seen >= price_cutoff)
        listed_on = self.last_listed_on and min(self.last_listed_on, day)
        return replace(
            self.listing,
            unit_types=units,
            from_price=from_price,
            withdrawn=is_withdrawn(listed_on, run_cutoff),
        )

    def _unit_on(
        self, unit: UnitTypeListing, day: date, cutoff: date | None
    ) -> UnitTypeListing | None:
        points = [p for p in self.unit_prices.get(unit.id, ()) if p.observed_on <= day]
        if not points:
            return None  # not in the catalog yet
        last = points[-1]
        latest = LatestPrice(last.price_cop, last.observed_on, last.source)
        sold_on = self.sold_on.get(unit.id)
        status = unit_type_status(latest, cutoff, sold=sold_on is not None and sold_on <= day)
        return replace(unit, latest_price=latest, first_price=points[0], status=status)
