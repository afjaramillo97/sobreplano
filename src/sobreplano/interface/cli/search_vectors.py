"""Write the shared vectors of the search: the same projects and searches for both languages.

The expected slugs are written by hand here, never computed: pytest checks domain/search.py
against them and Vitest checks web/src/lib/search.ts (SPEC 17b).
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sobreplano.domain.catalog import HousingClass, Municipality, SaleStatus
from sobreplano.domain.listings import (
    FromPrice,
    LatestPrice,
    PricePoint,
    ProjectListing,
    PublicationStatus,
    UnitTypeListing,
)
from sobreplano.domain.pricing import ObservationSource
from sobreplano.domain.search import SearchCriteria
from sobreplano.interface.api.schemas import ProjectOut

REPO_ROOT = Path(__file__).resolve().parents[4]
VECTORS_PATH = REPO_ROOT / "web" / "tests" / "fixtures" / "search-vectors.json"

M = 1_000_000
DAY = date(2026, 12, 24)
CURRENT, SOLD = PublicationStatus.CURRENT, PublicationStatus.SOLD
NOT_PUBLISHED = PublicationStatus.NOT_PUBLISHED


def _unit(
    slug: str,
    name: str,
    price: int | None,
    rooms: tuple[int | None, int | None],
    private: str | None,
    built: str | None = None,
    status: PublicationStatus = CURRENT,
) -> UnitTypeListing:
    source = ObservationSource.SCRAPER
    return UnitTypeListing(
        id=uuid5(NAMESPACE_URL, f"{slug}/{name}"),
        name=name,
        private_area_m2=Decimal(private) if private else None,
        built_area_m2=Decimal(built) if built else None,
        bedrooms=rooms[0],
        bathrooms=rooms[1],
        latest_price=None if price is None else LatestPrice(price, DAY, source),
        first_price=None if price is None else PricePoint(DAY, price, source),
        status=status,
    )


def _project(
    slug: str,
    name: str,
    municipality: Municipality,
    units: list[UnitTypeListing],
    *,
    developer: tuple[str, str] = ("ceiba-urbana", "Ceiba Urbana"),
    neighborhood: str | None = None,
    sale: SaleStatus = SaleStatus.SELLING,
    housing: HousingClass = HousingClass.UNKNOWN,
    own: FromPrice | None = None,
    withdrawn: bool = False,
) -> ProjectListing:
    return ProjectListing(
        id=uuid5(NAMESPACE_URL, slug),
        slug=slug,
        name=name,
        developer_name=developer[1],
        developer_slug=developer[0],
        municipality=municipality,
        neighborhood=neighborhood,
        location=None,
        source_url=f"https://example.com/{slug}",
        unit_types=units,
        sale_status=sale,
        housing_class=housing,
        from_price=own,
        withdrawn=withdrawn,
    )


_NOGAL = ("grupo-nogal", "Grupo Nogal")

PROJECTS: tuple[ProjectListing, ...] = (
    _project(
        "torre-zuniga",
        "Torre Zúñiga",
        Municipality.ENVIGADO,
        [
            _unit("torre-zuniga", "A", 400 * M, (2, 2), "60.00"),
            _unit("torre-zuniga", "B", 520 * M, (3, 2), "78.50"),
        ],
        neighborhood="Zúñiga",
        housing=HousingClass.NO_VIS,
    ),
    _project(
        "niquia-vis",
        "Niquía Real",
        Municipality.BELLO,
        [
            _unit("niquia-vis", "A", 240 * M, (2, 1), "46.88", "51.57"),
            # Sold and retired ones never answer a filter.
            _unit("niquia-vis", "B", 200 * M, (3, 2), "50.00", status=SOLD),
            _unit("niquia-vis", "C", 190 * M, (3, 2), "50.00", status=NOT_PUBLISHED),
        ],
        housing=HousingClass.VIS,
        developer=_NOGAL,
    ),
    # Rooms unknown, and only the built area.
    _project(
        "tropico",
        "Trópico",
        Municipality.BELLO,
        [_unit("tropico", "A", 166_800_000, (None, None), None, "30.10")],
        housing=HousingClass.VIS_VIP,
        sale=SaleStatus.LAUNCH,
        developer=_NOGAL,
    ),
    # Only the project's own "Desde": Velvet.
    _project(
        "velvet",
        "Velvet",
        Municipality.ITAGUI,
        [_unit("velvet", "A", 576 * M, (2, 2), "61.34", status=NOT_PUBLISHED)],
        own=FromPrice(619_800_000, DAY, current=True),
    ),
    # Its own "Desde" is under its only current unit type: the unit type decides.
    _project(
        "artevera",
        "Artevera",
        Municipality.SABANETA,
        [_unit("artevera", "A", 996 * M, (3, 3), "80.80")],
        own=FromPrice(580_900_000, DAY, current=True),
        housing=HousingClass.VIP,
    ),
    # A launch that took its price down: Reserva de los Bosques.
    _project(
        "reserva-bosques",
        "Reserva de los Bosques",
        Municipality.ENVIGADO,
        [_unit("reserva-bosques", "A", 2905 * M, (3, 5), None, "181.00", NOT_PUBLISHED)],
        sale=SaleStatus.LAUNCH,
    ),
    _project("mazzi", "Mazzi", Municipality.LA_ESTRELLA, [], sale=SaleStatus.LAUNCH),
    _project("sin-precio", "Sin Precio Aún", Municipality.CALDAS, []),
    # Out of the site's listing, whatever the search.
    _project(
        "retirado",
        "Retirado",
        Municipality.BELLO,
        [_unit("retirado", "A", 210 * M, (2, 2), "50.00", status=NOT_PUBLISHED)],
        housing=HousingClass.VIS,
    ),
    _project(
        "vendido",
        "Vendido",
        Municipality.BELLO,
        [_unit("vendido", "A", 210 * M, (2, 2), "50.00")],
        sale=SaleStatus.SOLD_OUT,
        housing=HousingClass.VIS,
    ),
    _project(
        "ya-no-esta",
        "Ya No Está",
        Municipality.BELLO,
        [_unit("ya-no-esta", "A", 210 * M, (2, 2), "50.00")],
        sale=SaleStatus.LAUNCH,
        withdrawn=True,
    ),
)


@dataclass(frozen=True)
class SearchCase:
    """A search and the slugs it must find, in alphabetical order."""

    name: str
    criteria: SearchCriteria
    expected: tuple[str, ...]


_ALL = (
    "artevera",
    "mazzi",
    "niquia-vis",
    "reserva-bosques",
    "sin-precio",
    "torre-zuniga",
    "tropico",
    "velvet",
)

CASES: tuple[SearchCase, ...] = (
    SearchCase("no filters: everything on offer", SearchCriteria(), _ALL),
    SearchCase("accents and case", SearchCriteria(q="  ZUÑIGA "), ("torre-zuniga",)),
    SearchCase(
        "a word in another field each", SearchCriteria(q="nogal bello"), ("niquia-vis", "tropico")
    ),
    SearchCase("a municipality by its name", SearchCriteria(q="itagui"), ("velvet",)),
    SearchCase("every word must be there", SearchCriteria(q="velvet bello"), ()),
    SearchCase(
        "two municipalities",
        SearchCriteria(municipalities=(Municipality.ENVIGADO, Municipality.ITAGUI)),
        ("reserva-bosques", "torre-zuniga", "velvet"),
    ),
    SearchCase("a developer", SearchCriteria(developer="grupo-nogal"), ("niquia-vis", "tropico")),
    SearchCase("an unknown developer", SearchCriteria(developer="otra"), ()),
    SearchCase(
        "up to a price, itself included",
        SearchCriteria(price_max=240 * M),
        ("niquia-vis", "tropico"),
    ),
    SearchCase("one peso under", SearchCriteria(price_max=240 * M - 1), ("tropico",)),
    SearchCase(
        "from a price: the project's own desde counts without current unit types",
        SearchCriteria(price_min=600 * M),
        ("artevera", "velvet"),
    ),
    SearchCase(
        "its own desde does not count with a current unit type",
        SearchCriteria(price_min=550 * M, price_max=600 * M),
        (),
    ),
    SearchCase(
        "any price filter drops the unpriced",
        SearchCriteria(price_min=0),
        ("artevera", "niquia-vis", "torre-zuniga", "tropico", "velvet"),
    ),
    SearchCase(
        "bedrooms: unknown never passes",
        SearchCriteria(bedrooms_min=1),
        ("artevera", "niquia-vis", "torre-zuniga"),
    ),
    SearchCase("bathrooms", SearchCriteria(bathrooms_min=3), ("artevera",)),
    SearchCase(
        "one unit type must meet them all",
        SearchCriteria(price_max=400 * M, bedrooms_min=3),
        (),
    ),
    SearchCase(
        "and one does", SearchCriteria(price_max=520 * M, bedrooms_min=3), ("torre-zuniga",)
    ),
    SearchCase(
        "the private area when known", SearchCriteria(area_min=47, area_max=60), ("torre-zuniga",)
    ),
    SearchCase("the built area when not", SearchCriteria(area_max=31), ("tropico",)),
    SearchCase("decimals against whole meters", SearchCriteria(area_min=79), ("artevera",)),
    SearchCase(
        "an area never asks the project's desde",
        SearchCriteria(area_min=1, price_min=600 * M),
        ("artevera",),
    ),
    SearchCase(
        "launches, priced or not",
        SearchCriteria(launch=True),
        ("mazzi", "reserva-bosques", "tropico"),
    ),
    SearchCase(
        "launches with a price", SearchCriteria(launch=True, price_max=900 * M), ("tropico",)
    ),
    SearchCase(
        "VIS, VIP and both", SearchCriteria(vis=True), ("artevera", "niquia-vis", "tropico")
    ),
    SearchCase(
        "VIS in Bello up to 250 M",
        SearchCriteria(municipalities=(Municipality.BELLO,), vis=True, price_max=250 * M),
        ("niquia-vis", "tropico"),
    ),
    SearchCase("VIS launches", SearchCriteria(launch=True, vis=True), ("tropico",)),
)


def _camel(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(word.capitalize() for word in rest)


def _search(criteria: SearchCriteria) -> dict[str, Any]:
    """Only what differs from an empty search, named as SearchState."""
    empty = SearchCriteria()
    return {
        _camel(field.name): getattr(criteria, field.name)
        for field in fields(criteria)
        if getattr(criteria, field.name) != getattr(empty, field.name)
    }


def render_vectors() -> str:
    """The vectors as stable text: indent 2 and a final newline."""
    vectors = {
        "projects": [ProjectOut.from_domain(p).model_dump(mode="json") for p in PROJECTS],
        "cases": [
            {"name": c.name, "search": _search(c.criteria), "expected": c.expected} for c in CASES
        ],
    }
    return json.dumps(vectors, indent=2, ensure_ascii=False) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Write the vectors; with --check, exit 1 if the file in the repo differs instead."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="compare with the file in the repo, write nothing"
    )
    args = parser.parse_args(argv)
    vectors = render_vectors()
    if args.check:
        current = VECTORS_PATH.read_text(encoding="utf-8") if VECTORS_PATH.exists() else None
        if current != vectors:
            print(f"{VECTORS_PATH} is out of date; run search_vectors without --check")
            return 1
        print(f"{VECTORS_PATH} is up to date")
        return 0
    VECTORS_PATH.write_text(vectors, encoding="utf-8")
    print(f"wrote {VECTORS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
