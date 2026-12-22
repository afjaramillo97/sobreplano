"""Scraping entities: runs, fetched pages, extraction results and the rules to accept them."""

import hashlib
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from statistics import median
from uuid import UUID
from zoneinfo import ZoneInfo

from sobreplano.domain.catalog import (
    GeoPoint,
    HousingClass,
    Municipality,
    SaleStatus,
    UnitType,
)
from sobreplano.domain.media import Areas, ProjectMedia, unit_type_for_areas

MIN_PRICE_COP = 50_000_000
MAX_PRICE_COP = 20_000_000_000
MIN_AREA_M2 = Decimal(15)
MAX_AREA_M2 = Decimal(1000)
MAX_ROOMS = 10
CENT = Decimal("0.01")
AREA_DRIFT_M2 = Decimal(1)  # how far an area may move for the same named unit type
MAX_PROJECT_NAME_LENGTH = 80
MAX_NEIGHBORHOOD_LENGTH = 60
MAX_UNIT_TYPE_NAME_LENGTH = 60
# A page with at least this many unit types that have a price and an area can say which of
# them is out of line with the others (SPEC 10).
MIN_UNIT_TYPES_FOR_OUTLIER_RULE = 3
OUTLIER_LOW_RATIO = Decimal("0.5")  # below half the others' median price per m²
OUTLIER_HIGH_RATIO = Decimal(2)  # above double it

# Text from a scraped page reaches the advisor through the database, so what looks like an
# instruction, markup or a link is refused (SPEC 10). Compared without accents or case.
_INJECTION_WORDS = (
    "ignora",
    "ignore",
    "instruc",
    "prompt",
    "sistema",
    "system",
    "asistente",
    "assistant",
)
_FORBIDDEN_CHARS = frozenset("<>{}`\n\r")
_URL_OR_EMAIL = re.compile(r"https?|www\.|\S@\S", re.IGNORECASE)


class ScrapeRunStatus(StrEnum):
    """Lifecycle of one scrape run of one developer."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    # Nothing done: another run held the lock, or one already succeeded today.
    SKIPPED = "skipped"


@dataclass(frozen=True)
class FetchedPage:
    """A page as the fetcher returned it; `url` is the final URL after redirects."""

    url: str
    status: int
    html: str
    fetched_at: datetime


@dataclass(frozen=True)
class FetchedFile:
    """A file as the fetcher returned it, as bytes: a PDF, a Word document or a page."""

    url: str
    status: int
    content: bytes
    content_type: str  # without parameters, lowercase; "" when the server sent none
    fetched_at: datetime


@dataclass(frozen=True)
class ParsedProjectPage:
    """What the deterministic parser reads from an in-scope project page.

    Municipality, slug and location never come from the model, so lat and lon cannot be swapped.
    """

    canonical_url: str
    municipality: Municipality
    slug: str
    location: GeoPoint | None  # None when the page has no map link nor manual entry
    text: str  # clean text sent to the extractor
    media: tuple[ProjectMedia, ...] = ()  # URLs only, read before the text is cleaned
    # Fixed labels of the site's template, so the parser reads them and not the model (SPEC 16).
    sale_status: SaleStatus = SaleStatus.UNKNOWN
    housing_class: HousingClass = HousingClass.UNKNOWN
    from_price_cop: int | None = None  # the project's own "Desde", tied to no unit type
    whatsapp_number: str | None = None
    # A short map link, whose point takes one more request; only when location is None.
    map_link: str | None = None


@dataclass(frozen=True)
class ScrapedPage:
    """A fetched page already stored in raw form; `url` is the canonical URL."""

    url: str
    http_status: int
    content_sha256: str  # hash of the raw HTML: names the stored file
    text_sha256: str  # hash of the clean text: the extraction reuse key
    storage_key: str
    fetched_at: datetime


@dataclass(frozen=True)
class ScrapeRun:
    """One pass over one developer's site on one day, with its counters."""

    id: UUID
    developer_id: UUID
    run_on: date
    started_at: datetime
    status: ScrapeRunStatus
    pages_fetched: int = 0
    pages_failed: int = 0
    observations_recorded: int = 0
    finished_at: datetime | None = None
    error: str | None = None


@dataclass(frozen=True)
class ExtractedUnitType:
    """A unit type as the model read it from the page, before validation."""

    name: str
    price_cop: int | None
    total_area_m2: Decimal | None
    private_area_m2: Decimal | None
    bedrooms: int | None  # the minimum when the page gives a range ("2 o 3 alcobas")
    bathrooms: int | None
    sold: bool = False  # its block says "Vendido"


@dataclass(frozen=True)
class ExtractedProject:
    """A project as the model read it; municipality, slug and location come from the parser."""

    name: str
    neighborhood: str | None
    unit_types: tuple[ExtractedUnitType, ...]


@dataclass(frozen=True)
class ExtractionResult:
    """An extraction with the model that made it and its token usage (constitution, principle 5)."""

    model: str  # "provider:model", part of the reuse key
    input_tokens: int
    output_tokens: int
    project: ExtractedProject
    prompt_version: str  # part of the reuse key; "legacy" for rows from before migration 0008


@dataclass(frozen=True)
class ValidUnitType:
    """A unit type that passed the rules; `warnings` lists the fields that were dropped."""

    name: str
    price_cop: int
    built_area_m2: Decimal | None
    private_area_m2: Decimal | None
    bedrooms: int | None
    bathrooms: int | None
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SoldUnitType:
    """A unit type its page marks as sold: enough to find the stored one, never to add it."""

    name: str
    built_area_m2: Decimal | None
    private_area_m2: Decimal | None
    bedrooms: int | None = None
    bathrooms: int | None = None


@dataclass(frozen=True)
class RejectedUnitType:
    """A unit type that failed the rules; it is counted and logged, never stored."""

    name: str
    reason: str


def validate_text(value: str, max_length: int) -> str | None:
    """The text without surrounding spaces if it is safe to store, else None.

    None when the text is empty, longer than max_length, has a line break, one of < > { } `,
    a URL or an email, or one of the words ignora, ignore, instruc, prompt, sistema, system,
    asistente, assistant (without accents or case). The caller decides what a refusal costs
    and logs it; the rules are conservative on purpose: a false positive loses one field
    with a warning, a false negative puts a stranger's text in front of the advisor.
    """
    text = value.strip()
    if not text or len(text) > max_length:
        return None
    if any(char in _FORBIDDEN_CHARS for char in text) or _URL_OR_EMAIL.search(text):
        return None
    plain = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    if any(word in plain for word in _INJECTION_WORDS):
        return None
    return text


def validate_unit_type(unit_type: ExtractedUnitType) -> ValidUnitType | RejectedUnitType:
    """Apply the range rules before anything reaches the append-only history.

    Rejects a unit type without a price in range, without at least one area in range, or
    whose name fails validate_text. An area or room count out of range is dropped to None and
    reported in `warnings`.
    """
    # First line of defence against model mistakes and injected text: the history cannot be fixed.
    name = validate_text(unit_type.name, MAX_UNIT_TYPE_NAME_LENGTH)
    if name is None:
        # The rejected name is the suspicious text: it is logged shortened, never stored.
        return RejectedUnitType(unit_type.name[:MAX_UNIT_TYPE_NAME_LENGTH], "name not accepted")
    price = unit_type.price_cop
    if price is None:
        return RejectedUnitType(unit_type.name, "no price")
    if not MIN_PRICE_COP <= price <= MAX_PRICE_COP:
        return RejectedUnitType(unit_type.name, f"price {price} out of range")

    warnings: list[str] = []
    built = _area_in_range("total_area_m2", unit_type.total_area_m2, warnings)
    private = _area_in_range("private_area_m2", unit_type.private_area_m2, warnings)
    if built is None and private is None:
        return RejectedUnitType(unit_type.name, "no area in range")

    return ValidUnitType(
        name=name,
        price_cop=price,
        built_area_m2=built,
        private_area_m2=private,
        bedrooms=_rooms_in_range("bedrooms", unit_type.bedrooms, warnings),
        bathrooms=_rooms_in_range("bathrooms", unit_type.bathrooms, warnings),
        warnings=tuple(warnings),
    )


@dataclass(frozen=True)
class UnitTypeScreening:
    """What a page's extracted unit types become: the ones to record and the ones refused."""

    accepted: list[ValidUnitType]
    rejected: list[RejectedUnitType]
    merged_duplicates: int  # unit types the page listed twice, kept once
    sold: list[SoldUnitType] = field(default_factory=list[SoldUnitType])


def screen_unit_types(extracted: Iterable[ExtractedUnitType]) -> UnitTypeScreening:
    """Validate each unit type, collapse duplicates, then drop price per m² outliers.

    The one place that decides what a page's unit types are worth storing, so the scraper
    and the evals cannot disagree. Order is kept; rejected lists every refusal, in the order
    each rule applied. A unit type marked as sold is neither: it goes to sold, and a price
    next to the mark is not recorded.
    """
    sold: list[SoldUnitType] = []
    accepted: list[ValidUnitType] = []
    rejected: list[RejectedUnitType] = []
    for unit_type in extracted:
        if unit_type.sold:
            sold.append(
                SoldUnitType(
                    name=unit_type.name,
                    built_area_m2=unit_type.total_area_m2,
                    private_area_m2=unit_type.private_area_m2,
                    bedrooms=_rooms_in_range("bedrooms", unit_type.bedrooms, []),
                    bathrooms=_rooms_in_range("bathrooms", unit_type.bathrooms, []),
                )
            )
            continue
        checked = validate_unit_type(unit_type)
        if isinstance(checked, RejectedUnitType):
            rejected.append(checked)
        else:
            accepted.append(checked)
    # Before the outlier rule: a unit type listed twice must not weigh twice in the median.
    deduped = dedupe_unit_types(accepted)
    kept, outliers = reject_price_outliers(deduped)
    return UnitTypeScreening(kept, [*rejected, *outliers], len(accepted) - len(deduped), sold)


def reject_price_outliers(
    valid: Sequence[ValidUnitType],
) -> tuple[list[ValidUnitType], list[RejectedUnitType]]:
    """Split off the unit types whose price per m² is far from their page's other unit types.

    Applies only when at least 3 unit types have a price and an area. A unit type is refused
    when its price per m² (private area, else built, as the read API) is below 50 % or above
    200 % of the median of the others' on the same page. This is the control against a
    forged block with a believable shape: a model cannot tell it from a real one, but its
    price rarely fits the rest of the page. A fake priced like the real ones still gets in.
    """
    per_m2 = {i: _price_per_m2(unit) for i, unit in enumerate(valid)}
    comparable = {i: value for i, value in per_m2.items() if value is not None}
    if len(comparable) < MIN_UNIT_TYPES_FOR_OUTLIER_RULE:
        return list(valid), []
    kept: list[ValidUnitType] = []
    outliers: list[RejectedUnitType] = []
    for i, unit in enumerate(valid):
        value = comparable.get(i)
        if value is None:
            kept.append(unit)  # without an area it neither counts nor is judged
            continue
        others = median([other for j, other in comparable.items() if j != i])
        ratio = value / others
        if OUTLIER_LOW_RATIO <= ratio <= OUTLIER_HIGH_RATIO:
            kept.append(unit)
        else:
            reason = (
                f"price per m² outlier: {round(value)} is {ratio:.0%} of the median "
                f"{round(others)} of the page's other unit types"
            )
            outliers.append(RejectedUnitType(unit.name, reason))
    return kept, outliers


def _price_per_m2(unit: ValidUnitType) -> Decimal | None:
    area = unit.private_area_m2 if unit.private_area_m2 is not None else unit.built_area_m2
    return None if area is None else Decimal(unit.price_cop) / area


def content_sha256(html: str) -> str:
    """Hex SHA-256 of the raw HTML's UTF-8 bytes: the name of the stored raw file."""
    return hashlib.sha256(html.encode("utf-8")).hexdigest()


def text_sha256(text: str) -> str:
    """Hex SHA-256 of the clean text's UTF-8 bytes: the extraction reuse key.

    The clean text is all the model sees, so the same text gives the same extraction even
    when the HTML around it changes (per-request form tokens change it every day).
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def raw_page_key(developer_slug: str, page: FetchedPage) -> str:
    """Storage key of a page's raw HTML: {developer}/{YYYY-MM-DD}/{sha256}.html.

    The day is the Bogotá date of fetched_at, the same day the price observation gets.
    Every RawPageStore uses this key, so disk and S3 stay interchangeable.
    """
    day = page.fetched_at.astimezone(ZoneInfo("America/Bogota")).date().isoformat()
    return f"{developer_slug}/{day}/{content_sha256(page.html)}.html"


def normalize_unit_type_name(name: str) -> str:
    """Key to match a unit type across days: NFKC, casefold, single spaces.

    "TIPO  B", "Tipo B" and "Tipo B " give the same key; NFKC also folds "m²" into "m2".
    """
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", name)).strip().casefold()


def dedupe_unit_types(valid: list[ValidUnitType]) -> list[ValidUnitType]:
    """Collapse unit types a page lists more than once, keeping the page order.

    Same normalized name and same areas is one unit type read twice (a summary and a
    card): it is kept once and, if the prices differ, with the lowest one, since sites
    publish "from" prices; the kept unit type gets a warning naming both prices. Same
    name with different areas are different unit types: each gets its area appended
    ("Tipo A · 55.58 m²"), so the stored names stay unique within the project.
    """
    kept: dict[tuple[str, Decimal | None, Decimal | None], ValidUnitType] = {}
    for unit in valid:
        key = (normalize_unit_type_name(unit.name), unit.built_area_m2, unit.private_area_m2)
        first = kept.get(key)
        if first is None:
            kept[key] = unit
        elif unit.price_cop != first.price_cop:
            low, high = sorted((first, unit), key=lambda u: u.price_cop)
            warning = f"listed twice, at {low.price_cop} and {high.price_cop}: kept the lowest"
            kept[key] = replace(low, warnings=(*low.warnings, warning))

    same_name = Counter(name for name, _, _ in kept)
    deduped = list(kept.values())
    for name, count in same_name.items():
        if count > 1:
            _append_areas(deduped, name)
    return deduped


def valid_from_price(price_cop: int | None) -> int | None:
    """A project's "Desde" if it is in the accepted price range, else None ("Desde $0")."""
    if price_cop is None or not MIN_PRICE_COP <= price_cop <= MAX_PRICE_COP:
        return None
    return price_cop


def unit_types_with_same_area(
    valid: ValidUnitType | SoldUnitType, stored: Iterable[UnitType]
) -> list[UnitType]:
    """Stored unit types with the same built or the same private area, to two decimals.

    Lets a page that renames a unit type ("Planta Apartamento 60.01 m2" for the seed's
    "Tipo 04") keep its history. The caller only uses the result when it has exactly one
    unit type: two candidates sharing an area are ambiguous.
    """
    return [
        unit_type
        for unit_type in stored
        if _same_area(unit_type.built_area_m2, valid.built_area_m2)
        or _same_area(unit_type.private_area_m2, valid.private_area_m2)
    ]


def unit_type_named(name: str, areas: Areas, stored: Iterable[UnitType]) -> UnitType | None:
    """The one stored unit type with this name and about the same area, else None.

    About: within AREA_DRIFT_M2, since a page may round an area it gave before (Linz went
    from 91.00 to 91.02). Two unit types may share a name on one page, never both.
    """
    key = normalize_unit_type_name(name)
    total, private = areas
    matches = [
        unit_type
        for unit_type in stored
        if normalize_unit_type_name(unit_type.name) == key
        and (
            _close_area(unit_type.built_area_m2, total)
            or _close_area(unit_type.private_area_m2, private)
        )
    ]
    return matches[0] if len(matches) == 1 else None


def stored_unit_type_of(item: ProjectMedia, stored: Sequence[UnitType]) -> UnitType | None:
    """The stored unit type a floor plan or tour belongs to: by name, else by area, else None.

    The name of its block settles what the area cannot: Parc Avignon repeats every area in
    two towers.
    """
    if item.unit_areas is None:
        return None
    if item.unit_name is not None:
        named = unit_type_named(item.unit_name, item.unit_areas, stored)
        if named is not None:
            return named
    return unit_type_for_areas(item.unit_areas, stored)


def _close_area(a: Decimal | None, b: Decimal | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= AREA_DRIFT_M2


def _same_area(a: Decimal | None, b: Decimal | None) -> bool:
    return a is not None and b is not None and a.quantize(CENT) == b.quantize(CENT)


def _append_areas(units: list[ValidUnitType], name: str) -> None:
    indexes = [i for i, u in enumerate(units) if normalize_unit_type_name(u.name) == name]
    labels = [_area_label(_main_area(units[i])) for i in indexes]
    # Same built area, different private area: one area is not enough to tell them apart.
    if len(set(labels)) < len(labels):
        labels = [
            f"{_area_label(units[i].built_area_m2)} / {_area_label(units[i].private_area_m2)}"
            for i in indexes
        ]
    for i, label in zip(indexes, labels, strict=True):
        units[i] = replace(units[i], name=f"{units[i].name} · {label}")


def _main_area(unit: ValidUnitType) -> Decimal | None:
    return unit.built_area_m2 if unit.built_area_m2 is not None else unit.private_area_m2


def _area_label(area: Decimal | None) -> str:
    # normalize() drops trailing zeros ("52.00" -> "52"); "f" avoids "1E+2" for 100.
    return "?" if area is None else f"{area.normalize():f} m²"


def _area_in_range(label: str, area: Decimal | None, warnings: list[str]) -> Decimal | None:
    if area is None:
        return None
    if not MIN_AREA_M2 <= area <= MAX_AREA_M2:
        warnings.append(f"{label} {area} out of range, dropped")
        return None
    return area


def _rooms_in_range(label: str, rooms: int | None, warnings: list[str]) -> int | None:
    if rooms is None:
        return None
    if not 0 <= rooms <= MAX_ROOMS:
        warnings.append(f"{label} {rooms} out of range, dropped")
        return None
    return rooms
