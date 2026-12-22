"""Unit tests for the rules of the listing read models: price per m², change, filters, status."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from sobreplano.domain.catalog import Municipality, SaleStatus
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.listings import (
    ACCENTED,
    PLAIN,
    PUBLICATION_WINDOW_DAYS,
    AreaBasis,
    FromPrice,
    LatestPrice,
    PricePoint,
    ProjectFilters,
    ProjectListing,
    ProjectStatus,
    PublicationStatus,
    UnitTypeListing,
    is_withdrawn,
    normalize_name,
    publication_cutoff,
    unit_type_status,
)
from sobreplano.domain.pricing import ObservationSource


def make_unit_type(
    private_area_m2: str | None,
    built_area_m2: str | None,
    price_cop: int | None,
    first_price: PricePoint | None = None,
) -> UnitTypeListing:
    return UnitTypeListing(
        id=uuid4(),
        name="Tipo 02",
        private_area_m2=Decimal(private_area_m2) if private_area_m2 else None,
        built_area_m2=Decimal(built_area_m2) if built_area_m2 else None,
        bedrooms=1,
        bathrooms=2,
        latest_price=(
            LatestPrice(price_cop, date(2026, 10, 28), ObservationSource.MANUAL)
            if price_cop is not None
            else None
        ),
        first_price=first_price,
        status=PublicationStatus.CURRENT if price_cop is not None else PublicationStatus.NO_PRICE,
    )


def make_with_prices(
    first: int | None, latest: int | None, same_day: bool = False
) -> UnitTypeListing:
    """A unit type whose first price is on 28 Oct and whose latest is on 3 Nov (or 28 Oct)."""
    first_point = (
        PricePoint(date(2026, 10, 28), first, ObservationSource.MANUAL)
        if first is not None
        else None
    )
    unit_type = make_unit_type("54.98", None, latest, first_price=first_point)
    if latest is None or same_day:
        return unit_type
    return replace(
        unit_type,
        latest_price=LatestPrice(latest, date(2026, 11, 3), ObservationSource.SCRAPER),
    )


def test_price_per_m2_uses_private_area_when_present() -> None:
    unit_type = make_unit_type("54.98", "60.67", 716_500_000)
    assert unit_type.area_basis == AreaBasis.PRIVATE
    assert unit_type.price_per_m2_cop == round(716_500_000 / 54.98)


def test_price_per_m2_falls_back_to_built_area() -> None:
    unit_type = make_unit_type(None, "60.00", 600_000_000)
    assert unit_type.area_basis == AreaBasis.BUILT
    assert unit_type.price_per_m2_cop == 10_000_000


def test_price_per_m2_is_none_without_price() -> None:
    unit_type = make_unit_type("54.98", None, None)
    assert unit_type.latest_price is None
    assert unit_type.price_per_m2_cop is None


def test_price_per_m2_rounds_to_whole_pesos() -> None:
    # 100 / 3 = 33.33... rounds down; 200 / 3 = 66.66... rounds up.
    assert make_unit_type("3", None, 100).price_per_m2_cop == 33
    assert make_unit_type("3", None, 200).price_per_m2_cop == 67


def test_change_since_first_when_price_rises() -> None:
    assert make_with_prices(100_000_000, 110_000_000).change_since_first_pct == 10.0


def test_change_since_first_when_price_falls() -> None:
    assert make_with_prices(200_000_000, 190_000_000).change_since_first_pct == -5.0


def test_change_since_first_is_zero_when_price_is_equal() -> None:
    assert make_with_prices(716_500_000, 716_500_000).change_since_first_pct == 0.0


def test_change_since_first_in_pesos_is_given_ready_made() -> None:
    assert make_with_prices(410_000_000, 445_000_000).change_since_first_cop == 35_000_000
    assert make_with_prices(380_000_000, 360_000_000).change_since_first_cop == -20_000_000


def test_change_since_first_in_pesos_is_none_without_a_change_to_report() -> None:
    assert make_with_prices(300_000_000, 300_000_000).change_since_first_cop == 0
    assert make_unit_type("50", None, None).change_since_first_cop is None


def test_change_since_first_rounds_to_one_decimal() -> None:
    # 1 / 3 % -> 0.333... -> 0.3
    assert make_with_prices(300_000_000, 301_000_000).change_since_first_pct == 0.3


def test_change_since_first_is_none_with_a_single_day() -> None:
    assert make_with_prices(100_000_000, 100_000_000, same_day=True).change_since_first_pct is None


def test_change_since_first_is_none_without_prices() -> None:
    assert make_with_prices(None, None).change_since_first_pct is None


def test_filters_default_to_no_filter() -> None:
    assert ProjectFilters() == ProjectFilters(developer=None, min_price=None)


def test_filters_accept_equal_minimum_and_maximum() -> None:
    ProjectFilters(min_price=5, max_price=5, min_area=Decimal("40"), max_area=Decimal("40"))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_price": 900, "max_price": 100},
        {"min_area": Decimal("80"), "max_area": Decimal("40")},
        {"min_price": 0},
        {"max_price": -1},
        {"min_bedrooms": 0},
        {"min_area": Decimal("0")},
        {"max_area": Decimal("-5")},
    ],
)
def test_filters_reject_invalid_values(kwargs: dict[str, int | Decimal]) -> None:
    with pytest.raises(DomainValidationError):
        ProjectFilters(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Réflex Living", "reflex living"),
        ("  ÁRTIKO ", "artiko"),
        ("Pingüino Ñandú", "pinguino nandu"),
    ],
)
def test_normalize_name_drops_case_accents_and_spaces(text: str, expected: str) -> None:
    assert normalize_name(text) == expected


def test_accent_table_matches_normalize_name() -> None:
    # The SQL side translates ACCENTED to PLAIN; both sides must agree.
    assert normalize_name(ACCENTED) == PLAIN


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_filter_is_rejected(name: str) -> None:
    with pytest.raises(DomainValidationError, match="name"):
        ProjectFilters(name=name)


def day(n: int) -> date:
    return date(2026, 12, n)


def latest_on(observed_on: date) -> LatestPrice:
    return LatestPrice(426_000_000, observed_on, ObservationSource.SCRAPER)


def make_project(*statuses: PublicationStatus) -> ProjectListing:
    return ProjectListing(
        id=uuid4(),
        slug="reflex-living",
        name="Réflex Living",
        developer_name="Londoño Gómez",
        developer_slug="londono-gomez",
        municipality=Municipality.SABANETA,
        neighborhood=None,
        location=None,
        source_url="https://example.com/reflex",
        unit_types=[replace(make_unit_type("54.98", None, 1), status=s) for s in statuses],
    )


def test_publication_window_is_three_days() -> None:
    assert PUBLICATION_WINDOW_DAYS == 3


def test_cutoff_is_the_oldest_of_the_last_three_days() -> None:
    assert publication_cutoff([day(1), day(5), day(3), day(4)]) == day(3)


def test_cutoff_with_fewer_days_than_the_window_is_the_oldest() -> None:
    assert publication_cutoff([day(5), day(4)]) == day(4)
    assert publication_cutoff([day(5)]) == day(5)


def test_cutoff_counts_repeated_days_once() -> None:
    # Many observations a day (one per unit type) are still one day of the window.
    assert publication_cutoff([day(5), day(5), day(5), day(4), day(4), day(3), day(2)]) == day(3)


def test_cutoff_does_not_move_during_a_scraper_outage() -> None:
    # Observed on 23, 24 and 25 Nov, then nothing from 26 to 29: the window stays put, and
    # the next successful run (30 Nov) moves it by one day only.
    outage = [date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 25)]
    assert publication_cutoff(outage) == date(2026, 11, 23)
    assert publication_cutoff([*outage, date(2026, 11, 30)]) == date(2026, 11, 24)


def test_cutoff_is_none_without_observations() -> None:
    assert publication_cutoff([]) is None


def test_unit_type_seen_on_or_after_the_cutoff_is_current() -> None:
    assert unit_type_status(latest_on(day(3)), day(3)) == PublicationStatus.CURRENT
    assert unit_type_status(latest_on(day(4)), day(3)) == PublicationStatus.CURRENT


def test_unit_type_last_seen_before_the_cutoff_is_not_published() -> None:
    assert (
        unit_type_status(latest_on(date(2026, 11, 25)), day(3)) == PublicationStatus.NOT_PUBLISHED
    )


def test_unit_type_without_price_has_no_price() -> None:
    assert unit_type_status(None, day(3)) == PublicationStatus.NO_PRICE
    assert unit_type_status(None, None) == PublicationStatus.NO_PRICE


def test_unit_type_with_price_and_no_cutoff_is_current() -> None:
    assert unit_type_status(latest_on(day(1)), None) == PublicationStatus.CURRENT


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (
            [PublicationStatus.NOT_PUBLISHED, PublicationStatus.CURRENT],
            ProjectStatus.CURRENT,
        ),
        (
            [PublicationStatus.NO_PRICE, PublicationStatus.CURRENT],
            ProjectStatus.CURRENT,
        ),
        (
            [PublicationStatus.NOT_PUBLISHED, PublicationStatus.NO_PRICE],
            ProjectStatus.NOT_PUBLISHED,
        ),
        ([PublicationStatus.NOT_PUBLISHED], ProjectStatus.NOT_PUBLISHED),
        ([PublicationStatus.NO_PRICE], ProjectStatus.NO_PRICE),
        ([], ProjectStatus.NO_PRICE),
    ],
)
def test_project_status_follows_its_unit_types(
    statuses: list[PublicationStatus], expected: ProjectStatus
) -> None:
    assert make_project(*statuses).status == expected


CUTOFF = date(2026, 12, 19)


def make_listing(
    *statuses: PublicationStatus,
    sale_status: SaleStatus = SaleStatus.SELLING,
    from_price: FromPrice | None = None,
    withdrawn: bool = False,
) -> ProjectListing:
    units = [
        replace(
            make_unit_type(
                "50", None, None if status is PublicationStatus.NO_PRICE else 300_000_000
            ),
            status=status,
        )
        for status in statuses
    ]
    return ProjectListing(
        id=uuid4(),
        slug="velvet",
        name="Velvet",
        developer_name="Constructora",
        developer_slug="constructora",
        municipality=Municipality.ITAGUI,
        neighborhood=None,
        location=None,
        source_url="https://example.com",
        unit_types=units,
        sale_status=sale_status,
        from_price=from_price,
        withdrawn=withdrawn,
    )


SEEN_TODAY = FromPrice(619_800_000, date(2026, 12, 21), current=True)
SEEN_LONG_AGO = FromPrice(619_800_000, date(2026, 12, 1), current=False)


def test_sold_out_comes_before_every_other_status() -> None:
    listing = make_listing(
        PublicationStatus.CURRENT,
        sale_status=SaleStatus.SOLD_OUT,
        from_price=SEEN_TODAY,
        withdrawn=True,
    )
    assert listing.status is ProjectStatus.SOLD_OUT


def test_withdrawn_comes_before_a_current_price() -> None:
    assert make_listing(PublicationStatus.CURRENT, withdrawn=True).status is ProjectStatus.WITHDRAWN


def test_a_current_from_price_keeps_a_project_current_without_unit_prices() -> None:
    # Velvet, 2026-12-18: every plan says "Consultar precios" and only the header has a price.
    listing = make_listing(PublicationStatus.NOT_PUBLISHED, from_price=SEEN_TODAY)
    assert listing.status is ProjectStatus.CURRENT
    assert make_listing(from_price=SEEN_TODAY).status is ProjectStatus.CURRENT


@pytest.mark.parametrize(
    ("listing", "expected"),
    [
        (make_listing(from_price=SEEN_LONG_AGO), ProjectStatus.NOT_PUBLISHED),
        (make_listing(PublicationStatus.SOLD), ProjectStatus.NOT_PUBLISHED),
        (make_listing(PublicationStatus.NO_PRICE), ProjectStatus.NO_PRICE),
        (make_listing(sale_status=SaleStatus.UNKNOWN), ProjectStatus.NO_PRICE),
        (
            make_listing(PublicationStatus.SOLD, PublicationStatus.CURRENT),
            ProjectStatus.CURRENT,
        ),
    ],
)
def test_the_rest_of_the_project_statuses(listing: ProjectListing, expected: ProjectStatus) -> None:
    assert listing.status is expected


def test_a_sold_unit_type_is_sold_whatever_its_price() -> None:
    today = LatestPrice(300_000_000, date(2026, 12, 21), ObservationSource.SCRAPER)
    assert unit_type_status(today, CUTOFF, sold=True) is PublicationStatus.SOLD
    assert unit_type_status(None, CUTOFF, sold=True) is PublicationStatus.SOLD


def test_withdrawn_at_the_edges_of_the_window() -> None:
    assert not is_withdrawn(CUTOFF, CUTOFF)  # listed on the oldest day of the window
    assert is_withdrawn(date(2026, 12, 18), CUTOFF)
    assert not is_withdrawn(None, CUTOFF)  # loaded by hand, never seen in a listing
    assert not is_withdrawn(date(2026, 12, 18), None)  # the developer has no runs
