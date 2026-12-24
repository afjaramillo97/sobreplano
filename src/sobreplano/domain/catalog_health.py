"""What the weekly health report checks of the catalog (SPEC 16): pure rules, no I/O.

It exists because of Velvet: a developer stopped printing a price per unit type, the project
left the listing three days later, and nothing said so.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from sobreplano.domain.catalog import (
    VIS_CLASSES,
    HousingClass,
    SaleStatus,
    exceeds_vis_cap,
)
from sobreplano.domain.listings import ProjectListing, PublicationStatus
from sobreplano.domain.media import MediaKind

# Runs of a developer without a price of a project it still lists, before it is reported.
RUNS_WITHOUT_PRICE = 2
# A launch this many runs without a price is waiting for one, not broken: no longer news.
LAUNCH_RUNS_WITHOUT_PRICE = 14


@dataclass(frozen=True)
class CatalogEntry:
    """A project as the checks see it, with the last day its developer listed it."""

    listing: ProjectListing
    last_listed_on: date | None
    first_seen_on: date | None = None  # since when a launch may be waiting for its first price

    @property
    def last_priced_on(self) -> date | None:
        """The last day with a price, of a unit type or of the project."""
        days = [u.latest_price.observed_on for u in self.listing.unit_types if u.latest_price]
        if self.listing.from_price is not None:
            days.append(self.listing.from_price.observed_on)
        return max(days, default=None)

    @property
    def images(self) -> int:
        """How many images its gallery has."""
        return sum(1 for media in self.listing.media if media.kind is MediaKind.IMAGE)


@dataclass(frozen=True)
class ProjectSnapshot:
    """What is kept of a project to compare it a week later."""

    name: str
    sale_status: SaleStatus
    housing_class: HousingClass
    images: int


Snapshot = Mapping[str, ProjectSnapshot]  # by project slug


@dataclass(frozen=True)
class Finding:
    """One thing to look at, about one project."""

    slug: str
    project: str
    detail: str  # in Spanish: it goes into the email as is


@dataclass(frozen=True)
class HealthReport:
    """The findings of a day, by check, and since when the changes count."""

    taken_on: date
    compared_with: date | None  # None in the first report: no changes to tell
    without_price: list[Finding] = field(default_factory=list[Finding])
    changes: list[Finding] = field(default_factory=list[Finding])
    shrunk_galleries: list[Finding] = field(default_factory=list[Finding])
    without_location: list[Finding] = field(default_factory=list[Finding])
    without_rooms: list[Finding] = field(default_factory=list[Finding])
    over_vis_cap: list[Finding] = field(default_factory=list[Finding])

    @property
    def total(self) -> int:
        """How many findings there are: the CatalogAnomalies metric."""
        return sum(
            len(findings)
            for findings in (
                self.without_price,
                self.changes,
                self.shrunk_galleries,
                self.without_location,
                self.without_rooms,
                self.over_vis_cap,
            )
        )


def snapshot_of(entries: Sequence[CatalogEntry]) -> dict[str, ProjectSnapshot]:
    """What to keep of the catalog for next week's comparison."""
    return {
        entry.listing.slug: ProjectSnapshot(
            name=entry.listing.name,
            sale_status=entry.listing.sale_status,
            housing_class=entry.listing.housing_class,
            images=entry.images,
        )
        for entry in entries
    }


def check_catalog(
    entries: Sequence[CatalogEntry],
    run_days: Mapping[str, Sequence[date]],
    minimum_wage_cop: int | None,
    previous: Snapshot | None,
    *,
    taken_on: date,
    compared_with: date | None,
) -> HealthReport:
    """Run every check over the catalog.

    run_days are the recent days with a succeeded run, by developer slug, so a scraper outage
    does not make its projects look unpriced. Without a minimum wage for the year the VIS cap
    is not checked.
    """
    report = HealthReport(taken_on=taken_on, compared_with=compared_with)
    for entry in sorted(entries, key=lambda e: (e.listing.developer_name, e.listing.name)):
        listing = entry.listing
        before = previous.get(listing.slug) if previous else None
        if before is not None:
            report.changes.extend(_changes(entry, before))
        days = run_days.get(listing.developer_slug, ())
        still_listed = bool(days) and entry.last_listed_on == max(days)
        if not still_listed or listing.sale_status in (SaleStatus.SOLD_OUT, SaleStatus.NOT_HOUSING):
            continue
        if before is not None and entry.images * 2 < before.images:
            detail = f"pasó de {before.images} a {entry.images} fotos"
            report.shrunk_galleries.append(_finding(entry, detail))
        report.without_price.extend(_without_price(entry, days))
        if listing.location is None:
            report.without_location.append(_finding(entry, "no sale en el mapa"))
        report.without_rooms.extend(_without_rooms(entry))
        if minimum_wage_cop is not None:
            report.over_vis_cap.extend(_over_vis_cap(entry, minimum_wage_cop))
    return report


def _finding(entry: CatalogEntry, detail: str) -> Finding:
    return Finding(entry.listing.slug, entry.listing.name, detail)


def _changes(entry: CatalogEntry, before: ProjectSnapshot) -> list[Finding]:
    found: list[Finding] = []
    if entry.listing.sale_status is not before.sale_status:
        detail = f"estado de venta: {before.sale_status.value} → {entry.listing.sale_status.value}"
        found.append(_finding(entry, detail))
    if entry.listing.housing_class is not before.housing_class:
        detail = f"VIS: {before.housing_class.value} → {entry.listing.housing_class.value}"
        found.append(_finding(entry, detail))
    return found


def _without_price(entry: CatalogEntry, days: Sequence[date]) -> list[Finding]:
    last = entry.last_priced_on
    missed = sum(1 for day in set(days) if last is None or day > last)
    if missed < RUNS_WITHOUT_PRICE:
        return []
    if entry.listing.sale_status is SaleStatus.LAUNCH:
        since = entry.first_seen_on
        # Without any price the count starts when the project appeared, not with the oldest run.
        waited = missed if last or since is None else sum(1 for day in set(days) if day >= since)
        if not RUNS_WITHOUT_PRICE <= waited < LAUNCH_RUNS_WITHOUT_PRICE:
            return []
    if last is None:
        return [_finding(entry, "nunca le hemos visto un precio")]
    return [_finding(entry, f"último precio el {last.isoformat()}, {missed} corridas sin precio")]


def _without_rooms(entry: CatalogEntry) -> list[Finding]:
    # Not the area: the schema refuses a unit type without one.
    names = [
        unit.name
        for unit in entry.listing.unit_types
        if unit.status is PublicationStatus.CURRENT and unit.bedrooms is None
    ]
    return [_finding(entry, f"sin habitaciones: {', '.join(names)}")] if names else []


def _over_vis_cap(entry: CatalogEntry, minimum_wage_cop: int) -> list[Finding]:
    listing = entry.listing
    if listing.housing_class not in VIS_CLASSES:
        return []
    prices = [
        (unit.name, unit.latest_price.price_cop)
        for unit in listing.unit_types
        if unit.status is PublicationStatus.CURRENT and unit.latest_price is not None
    ]
    if listing.from_price is not None and listing.from_price.current:
        prices.append(("precio del proyecto", listing.from_price.price_cop))
    over = [
        f"{name} ({price:,} COP)".replace(",", ".")
        for name, price in prices
        if exceeds_vis_cap(price, minimum_wage_cop, listing.municipality)
    ]
    return [_finding(entry, f"dice VIS y pasa el tope: {', '.join(over)}")] if over else []
