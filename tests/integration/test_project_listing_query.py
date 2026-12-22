"""Integration tests for SqlProjectListingQuery."""

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from factories import (
    MUNICIPALITY,
    OTHER_MUNICIPALITY,
    add_from_price,
    add_price,
    add_project,
    add_run,
    add_unit_type,
)
from sqlalchemy import update
from sqlalchemy.orm import Session

from sobreplano.domain.catalog import (
    Developer,
    GeoPoint,
    HousingClass,
    Municipality,
    Project,
    SaleStatus,
)
from sobreplano.domain.listings import (
    AreaBasis,
    FromPrice,
    ProjectFilters,
    ProjectPage,
    ProjectSort,
    ProjectStatus,
    PublicationStatus,
)
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.domain.pricing import ObservationSource
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.models import DeveloperRow
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery

pytestmark = pytest.mark.integration


def list_page(
    query: SqlProjectListingQuery,
    *,
    municipality: Municipality | None = None,
    sort: ProjectSort = ProjectSort.NAME,
    limit: int = 50,
    offset: int = 0,
) -> ProjectPage:
    """List with only the municipality as a filter, as the endpoint did before SPEC 07."""
    return query.list_projects(
        filters=ProjectFilters(municipality=municipality), sort=sort, limit=limit, offset=offset
    )


def search(
    query: SqlProjectListingQuery,
    developer: Developer,
    sort: ProjectSort = ProjectSort.NAME,
    **filters: int | Decimal | bool,
) -> ProjectPage:
    """List only the projects of `developer`, so seed data never enters the result."""
    return query.list_projects(
        filters=ProjectFilters(developer=developer.slug, **filters),  # type: ignore[arg-type]
        sort=sort,
        limit=50,
        offset=0,
    )


@pytest.fixture
def query(session: Session) -> SqlProjectListingQuery:
    return SqlProjectListingQuery(session)


def test_latest_price_is_the_most_recent_day(
    query: SqlProjectListingQuery,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Proyecto A")
    unit_type = add_unit_type(catalog, project, "Tipo 01", private_area_m2="50.00")
    add_price(observations, unit_type, 27, 400_000_000)
    add_price(observations, unit_type, 28, 450_000_000)

    page = list_page(query, municipality=MUNICIPALITY, limit=50, offset=0)

    [listing] = page.items
    assert listing.slug == project.slug
    assert listing.developer_slug == developer.slug
    assert listing.location == GeoPoint(lat=6.1735, lon=-75.5925)
    [unit] = listing.unit_types
    assert unit.latest_price is not None
    assert unit.latest_price.price_cop == 450_000_000
    assert unit.latest_price.observed_on == date(2026, 10, 28)
    assert unit.price_per_m2_cop == 9_000_000
    assert unit.area_basis == AreaBasis.PRIVATE


def test_unit_type_without_observations_has_no_price(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = add_project(catalog, developer, "Proyecto A")
    add_unit_type(catalog, project, "Tipo 01")

    [listing] = list_page(query, municipality=MUNICIPALITY, limit=50, offset=0).items

    [unit] = listing.unit_types
    assert unit.latest_price is None
    assert unit.price_per_m2_cop is None


def test_unit_types_are_ordered_by_name(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = add_project(catalog, developer, "Proyecto A")
    add_unit_type(catalog, project, "Tipo 02")
    add_unit_type(catalog, project, "Tipo 01", private_area_m2=None, built_area_m2="60.00")

    [listing] = list_page(query, municipality=MUNICIPALITY, limit=50, offset=0).items

    assert [unit.name for unit in listing.unit_types] == ["Tipo 01", "Tipo 02"]
    assert listing.unit_types[0].area_basis == AreaBasis.BUILT


def test_municipality_filter_applies_to_items_and_total(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_project(catalog, developer, "Proyecto A")
    add_project(catalog, developer, "Proyecto B")
    add_project(catalog, developer, "Proyecto C", municipality=OTHER_MUNICIPALITY)

    page = list_page(query, municipality=MUNICIPALITY, limit=50, offset=0)
    other = list_page(query, municipality=OTHER_MUNICIPALITY, limit=50, offset=0)

    assert page.total == 2
    assert [item.name for item in page.items] == ["Proyecto A", "Proyecto B"]
    assert other.total == 1


def test_without_filter_every_municipality_is_counted(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    before = list_page(query, municipality=None, limit=1, offset=0).total
    add_project(catalog, developer, "Proyecto A")
    add_project(catalog, developer, "Proyecto C", municipality=OTHER_MUNICIPALITY)

    assert list_page(query, municipality=None, limit=1, offset=0).total == before + 2


def test_pagination_keeps_total_and_order(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    for name in ("Proyecto C", "Proyecto A", "Proyecto B"):
        add_project(catalog, developer, name)

    first = list_page(query, municipality=MUNICIPALITY, limit=2, offset=0)
    second = list_page(query, municipality=MUNICIPALITY, limit=2, offset=2)
    beyond = list_page(query, municipality=MUNICIPALITY, limit=2, offset=10)

    assert [item.name for item in first.items] == ["Proyecto A", "Proyecto B"]
    assert [item.name for item in second.items] == ["Proyecto C"]
    assert first.total == second.total == beyond.total == 3
    assert beyond.items == []


def test_first_price_and_change_come_from_three_days(
    query: SqlProjectListingQuery,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Proyecto A")
    unit_type = add_unit_type(catalog, project, "Tipo 01", private_area_m2="50.00")
    # Inserted out of order: the first price is the oldest day, not the first row written.
    add_price(observations, unit_type, 28, 440_000_000, ObservationSource.SCRAPER)
    add_price(observations, unit_type, 26, 400_000_000)
    add_price(observations, unit_type, 27, 420_000_000)

    [listing] = list_page(query, municipality=MUNICIPALITY, limit=50, offset=0).items

    [unit] = listing.unit_types
    assert unit.first_price is not None
    assert unit.first_price.price_cop == 400_000_000
    assert unit.first_price.observed_on == date(2026, 10, 26)
    assert unit.first_price.source == ObservationSource.MANUAL
    assert unit.latest_price is not None
    assert unit.latest_price.source == ObservationSource.SCRAPER
    assert unit.latest_price is not None
    assert unit.latest_price.price_cop == 440_000_000
    assert unit.change_since_first_pct == 10.0


def test_first_price_is_none_without_observations(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = add_project(catalog, developer, "Proyecto A")
    add_unit_type(catalog, project, "Tipo 01")

    [listing] = list_page(query, municipality=MUNICIPALITY, limit=50, offset=0).items

    [unit] = listing.unit_types
    assert unit.first_price is None
    assert unit.change_since_first_pct is None


@pytest.fixture
def priced(
    catalog: SqlCatalogRepository, observations: SqlPriceObservationRepository, developer: Developer
) -> None:
    """Four projects of `developer`:

    - Barato:  2 bedrooms, 40 m², 300M  (and a 4 bedroom, 90 m², 900M unit)
    - Medio:   1 bedroom, 60 m², 500M
    - Caro:    3 bedrooms, 100 m², 800M
    - Sin precio: 2 bedrooms, 50 m², no observations
    """
    barato = add_project(catalog, developer, "Barato")
    add_price(
        observations,
        add_unit_type(catalog, barato, "A", private_area_m2="40.00", bedrooms=2),
        28,
        300_000_000,
    )
    add_price(
        observations,
        add_unit_type(catalog, barato, "B", private_area_m2="90.00", bedrooms=4),
        28,
        900_000_000,
    )
    medio = add_project(catalog, developer, "Medio")
    add_price(
        observations,
        add_unit_type(catalog, medio, "A", private_area_m2="60.00", bedrooms=1),
        28,
        500_000_000,
    )
    caro = add_project(catalog, developer, "Caro")
    add_price(
        observations,
        add_unit_type(catalog, caro, "A", private_area_m2="100.00", bedrooms=3),
        28,
        800_000_000,
    )
    add_unit_type(catalog, add_project(catalog, developer, "Sin precio"), "A")


def names(page: ProjectPage) -> list[str]:
    return [item.name for item in page.items]


@pytest.mark.usefixtures("priced")
def test_no_unit_type_filter_returns_every_project_and_unit_type(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = search(query, developer)

    assert names(page) == ["Barato", "Caro", "Medio", "Sin precio"]
    assert page.total == 4
    assert [len(item.unit_types) for item in page.items] == [2, 1, 1, 1]


@pytest.mark.usefixtures("priced")
def test_max_price_keeps_only_matching_unit_types(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = search(query, developer, max_price=500_000_000)

    assert names(page) == ["Barato", "Medio"]
    assert page.total == 2
    # The 900M unit of Barato does not match, so it is not in the response.
    assert [u.name for u in page.items[0].unit_types] == ["A"]


@pytest.mark.usefixtures("priced")
def test_min_price_alone(query: SqlProjectListingQuery, developer: Developer) -> None:
    page = search(query, developer, min_price=800_000_000)

    assert names(page) == ["Barato", "Caro"]
    assert [u.name for u in page.items[0].unit_types] == ["B"]


@pytest.mark.usefixtures("priced")
def test_min_bedrooms_alone(query: SqlProjectListingQuery, developer: Developer) -> None:
    page = search(query, developer, min_bedrooms=3)

    assert names(page) == ["Barato", "Caro"]
    assert page.total == 2


@pytest.mark.usefixtures("priced")
def test_area_range_alone(query: SqlProjectListingQuery, developer: Developer) -> None:
    page = search(query, developer, min_area=Decimal("50"), max_area=Decimal("95"))

    # Medio (60), Barato B (90) and Sin precio (50); Barato A (40) and Caro (100) are out.
    assert names(page) == ["Barato", "Medio", "Sin precio"]


@pytest.mark.usefixtures("priced")
def test_filters_must_hold_in_the_same_unit_type(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    # Barato has a cheap unit (2 bedrooms) and a big one (4 bedrooms) but none with 3 or more
    # bedrooms under 500M, so it must not match even though each filter holds somewhere.
    page = search(query, developer, min_bedrooms=3, max_price=500_000_000)

    assert page.items == []
    assert page.total == 0


@pytest.mark.usefixtures("priced")
def test_combined_filters(query: SqlProjectListingQuery, developer: Developer) -> None:
    page = search(query, developer, min_bedrooms=2, max_price=400_000_000)

    [barato] = page.items
    assert barato.name == "Barato"
    assert [u.name for u in barato.unit_types] == ["A"]
    assert page.total == 1


@pytest.mark.usefixtures("priced")
def test_unit_type_without_price_meets_no_price_filter(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    assert "Sin precio" not in names(search(query, developer, max_price=10_000_000_000))
    assert "Sin precio" not in names(search(query, developer, min_price=1))
    # Without a price filter it is still listed.
    assert "Sin precio" in names(search(query, developer, min_bedrooms=2))


@pytest.mark.usefixtures("priced")
def test_sort_by_price_puts_cheapest_first_and_unpriced_last(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = search(query, developer, ProjectSort.PRICE)

    assert names(page) == ["Barato", "Medio", "Caro", "Sin precio"]
    assert page.total == 4


@pytest.mark.usefixtures("priced")
def test_sort_by_price_uses_only_unit_types_that_match(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    # With min_price=400M Barato matches only through its 900M unit, so it moves after Medio.
    page = search(query, developer, ProjectSort.PRICE, min_price=400_000_000)

    assert names(page) == ["Medio", "Caro", "Barato"]


@pytest.mark.usefixtures("priced")
def test_sort_by_price_without_price_filters_is_stable_by_name(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_unit_type(catalog, add_project(catalog, developer, "Aaa sin tipologias"), "A")

    page = search(query, developer, ProjectSort.PRICE)

    assert names(page)[-2:] == ["Aaa sin tipologias", "Sin precio"]


def test_unknown_developer_gives_an_empty_page(query: SqlProjectListingQuery) -> None:
    page = query.list_projects(
        filters=ProjectFilters(developer=f"no-existe-{uuid4().hex}"),
        sort=ProjectSort.NAME,
        limit=50,
        offset=0,
    )

    assert page.items == []
    assert page.total == 0


@pytest.mark.usefixtures("priced")
def test_total_ignores_pagination_with_filters(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = query.list_projects(
        filters=ProjectFilters(developer=developer.slug, max_price=1_000_000_000),
        sort=ProjectSort.PRICE,
        limit=1,
        offset=1,
    )

    assert names(page) == ["Medio"]
    assert page.total == 3


@pytest.mark.usefixtures("priced")
def test_developer_filter_excludes_other_developers(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    other = Developer(
        id=uuid4(), name="Otra", slug=f"dev-{uuid4().hex[:8]}", website_url="https://example.com"
    )
    catalog.add_developer(other)
    add_project(catalog, other, "De otra")

    assert "De otra" not in names(search(query, developer))
    assert names(search(query, other)) == ["De otra"]


def test_get_project_returns_history_oldest_first(
    query: SqlProjectListingQuery,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Proyecto A")
    tipo_2 = add_unit_type(catalog, project, "Tipo 02")
    tipo_1 = add_unit_type(catalog, project, "Tipo 01")
    add_price(observations, tipo_2, 28, 700_000_000, ObservationSource.SCRAPER)
    add_price(observations, tipo_2, 26, 680_000_000)
    add_price(observations, tipo_1, 27, 500_000_000)

    detail = query.get_project(project.slug)

    assert detail is not None
    assert detail.project.slug == project.slug
    assert detail.project.developer_slug == developer.slug
    assert detail.project.location == GeoPoint(lat=6.1735, lon=-75.5925)
    assert [u.listing.name for u in detail.unit_types] == ["Tipo 01", "Tipo 02"]
    first, second = detail.unit_types
    assert [(p.observed_on, p.price_cop, p.source) for p in second.history] == [
        (date(2026, 10, 26), 680_000_000, ObservationSource.MANUAL),
        (date(2026, 10, 28), 700_000_000, ObservationSource.SCRAPER),
    ]
    assert len(first.history) == 1
    # The history of one unit type never leaks into another.
    assert first.history[0].price_cop == 500_000_000
    assert second.listing.latest_price is not None
    assert second.listing.latest_price.price_cop == 700_000_000
    assert second.listing.change_since_first_pct == 2.9


def test_get_project_without_location_or_prices(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = add_project(catalog, developer, "Proyecto A", location=None)
    add_unit_type(catalog, project, "Tipo 01")

    detail = query.get_project(project.slug)

    assert detail is not None
    assert detail.project.location is None
    [unit] = detail.unit_types
    assert unit.history == []
    assert unit.listing.first_price is None


def test_get_project_without_unit_types(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = add_project(catalog, developer, "Proyecto A")

    detail = query.get_project(project.slug)

    assert detail is not None
    assert detail.unit_types == []


def test_get_project_unknown_slug_is_none(query: SqlProjectListingQuery) -> None:
    assert query.get_project(f"no-existe-{uuid4().hex[:8]}") is None


def test_list_developers_counts_projects_and_orders_by_name(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    empty = Developer(
        id=uuid4(), name="Aaa sin proyectos", slug=f"dev-{uuid4().hex[:8]}", website_url="https://a"
    )
    catalog.add_developer(empty)
    add_project(catalog, developer, "Proyecto A")
    add_project(catalog, developer, "Proyecto B")

    summaries = query.list_developers()

    by_slug = {summary.slug: summary for summary in summaries}
    assert by_slug[developer.slug].projects == 2
    assert by_slug[developer.slug].name == developer.name
    assert by_slug[empty.slug].projects == 0
    assert [s.name for s in summaries] == sorted(s.name for s in summaries)


def test_name_filter_ignores_case_and_accents(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    tag = uuid4().hex[:6]  # local databases may hold real projects with similar names
    reflex = add_project(catalog, developer, f"Réflex Living {tag}")
    add_project(catalog, developer, f"Nature Aqua {tag}")

    for term in (f"reflex living {tag}", f"RÉFLEX LIVING {tag}", f"flex living {tag}"):
        page = query.list_projects(
            filters=ProjectFilters(name=term), sort=ProjectSort.NAME, limit=10, offset=0
        )
        assert [item.slug for item in page.items] == [reflex.slug], term
        assert page.total == 1


def test_name_filter_escapes_like_wildcards(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_project(catalog, developer, f"Proyecto {uuid4().hex[:6]}")
    page = query.list_projects(
        filters=ProjectFilters(name="%_%zz-no-such-name"), sort=ProjectSort.NAME, limit=10, offset=0
    )
    assert page.total == 0


def add_developer(catalog: SqlCatalogRepository, name: str) -> Developer:
    developer = Developer(
        id=uuid4(), name=name, slug=f"dev-{uuid4().hex[:8]}", website_url="https://example.com"
    )
    catalog.add_developer(developer)
    return developer


@pytest.fixture
def publication(
    catalog: SqlCatalogRepository, observations: SqlPriceObservationRepository, developer: Developer
) -> None:
    """`developer` observed something on 25 to 29 Oct, so its cutoff is 27 Oct:

    - Vigente:  A (2 bedrooms) seen 26 to 29 at 400M; Retirada (3 bedrooms) last seen 26 at 300M
    - Medio:    A seen 27 at 380M (current: the cutoff day itself)
    - Retirado: A seen 25 and 26 at 350M (the whole project is no longer published)
    - Sin precio: A with no observations

    Another developer observes on 30 and 31 Oct: its days never move `developer`'s cutoff.
    """
    vigente = add_project(catalog, developer, "Vigente")
    current = add_unit_type(catalog, vigente, "A", bedrooms=2)
    for day in (26, 27, 28, 29):
        add_price(observations, current, day, 400_000_000)
    add_price(
        observations, add_unit_type(catalog, vigente, "Retirada", bedrooms=3), 26, 300_000_000
    )
    add_price(
        observations,
        add_unit_type(catalog, add_project(catalog, developer, "Medio"), "A"),
        27,
        380_000_000,
    )
    retired = add_unit_type(catalog, add_project(catalog, developer, "Retirado"), "A")
    add_price(observations, retired, 25, 350_000_000)
    add_price(observations, retired, 26, 350_000_000)
    add_unit_type(catalog, add_project(catalog, developer, "Sin precio"), "A")

    later = add_unit_type(
        catalog, add_project(catalog, add_developer(catalog, "Otra"), "Otra"), "A"
    )
    add_price(observations, later, 30, 400_000_000)
    add_price(observations, later, 31, 400_000_000)


def statuses(page: ProjectPage) -> dict[str, ProjectStatus | PublicationStatus]:
    """Status of each project and of each unit type, keyed "Project" and "Project/Unit"."""
    result: dict[str, ProjectStatus | PublicationStatus] = {}
    for item in page.items:
        result[item.name] = item.status
        for unit in item.unit_types:
            result[f"{item.name}/{unit.name}"] = unit.status
    return result


@pytest.mark.usefixtures("publication")
def test_status_compares_each_unit_type_with_its_developer_cutoff(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    assert statuses(search(query, developer)) == {
        "Medio": PublicationStatus.CURRENT,
        "Medio/A": PublicationStatus.CURRENT,
        "Retirado": PublicationStatus.NOT_PUBLISHED,
        "Retirado/A": PublicationStatus.NOT_PUBLISHED,
        "Sin precio": PublicationStatus.NO_PRICE,
        "Sin precio/A": PublicationStatus.NO_PRICE,
        "Vigente": PublicationStatus.CURRENT,
        "Vigente/A": PublicationStatus.CURRENT,
        "Vigente/Retirada": PublicationStatus.NOT_PUBLISHED,
    }


@pytest.mark.usefixtures("publication")
def test_retired_unit_types_keep_their_last_price(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    [retired] = [item for item in search(query, developer).items if item.name == "Retirado"]
    [unit] = retired.unit_types
    assert unit.latest_price is not None
    assert unit.latest_price.price_cop == 350_000_000
    assert unit.latest_price.observed_on == date(2026, 10, 26)


@pytest.mark.usefixtures("publication")
def test_price_filters_only_count_current_unit_types(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    # Retirada (300M) and Retirado (350M) would match on their last price.
    assert search(query, developer, max_price=350_000_000).total == 0

    page = search(query, developer, max_price=400_000_000)
    assert names(page) == ["Medio", "Vigente"]
    assert [unit.name for unit in page.items[1].unit_types] == ["A"]

    page = search(query, developer, min_price=300_000_000, max_price=390_000_000)
    assert names(page) == ["Medio"]
    assert page.total == 1


@pytest.mark.usefixtures("publication")
def test_sort_by_price_uses_only_current_unit_types(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    # On their last prices the order would be Vigente (300M), Retirado (350M), Medio (380M).
    page = search(query, developer, ProjectSort.PRICE)
    assert names(page) == ["Medio", "Vigente", "Retirado", "Sin precio"]


@pytest.mark.usefixtures("publication")
def test_current_only_keeps_current_projects_and_unit_types(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = search(query, developer, current_only=True)

    assert names(page) == ["Medio", "Vigente"]
    assert page.total == len(page.items)
    assert statuses(page) == {
        "Medio": PublicationStatus.CURRENT,
        "Medio/A": PublicationStatus.CURRENT,
        "Vigente": PublicationStatus.CURRENT,
        "Vigente/A": PublicationStatus.CURRENT,
    }


@pytest.mark.usefixtures("publication")
def test_current_only_must_hold_in_the_same_unit_type_as_the_other_filters(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    # Vigente's 3 bedroom unit type is retired: its current one has 2 bedrooms.
    assert names(search(query, developer, min_bedrooms=3)) == ["Vigente"]
    page = search(query, developer, min_bedrooms=3, current_only=True)
    assert page.items == []
    assert page.total == 0


@pytest.mark.usefixtures("publication")
def test_current_only_is_paginated_with_the_same_total(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = query.list_projects(
        filters=ProjectFilters(developer=developer.slug, current_only=True),
        sort=ProjectSort.PRICE,
        limit=1,
        offset=1,
    )
    assert names(page) == ["Vigente"]
    assert page.total == 2


@pytest.mark.usefixtures("publication")
def test_get_project_gives_the_status_and_keeps_the_history(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    [retired] = [item for item in search(query, developer).items if item.name == "Retirado"]

    detail = query.get_project(retired.slug)

    assert detail is not None
    assert detail.project.status == PublicationStatus.NOT_PUBLISHED
    [unit] = detail.unit_types
    assert unit.listing.status == PublicationStatus.NOT_PUBLISHED
    assert [point.observed_on.day for point in unit.history] == [25, 26]


def test_a_scraper_outage_does_not_age_prices(
    query: SqlProjectListingQuery,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    # The scraper last ran on 22 Oct and no day came after it: the window is still
    # 20 to 22 Oct, so what it saw then is current, however late the read.
    project = add_project(catalog, developer, "Proyecto A")
    first = add_unit_type(catalog, project, "Tipo 01")
    second = add_unit_type(catalog, project, "Tipo 02")
    add_price(observations, first, 19, 400_000_000)
    add_price(observations, first, 20, 400_000_000)
    for day in (20, 21, 22):
        add_price(observations, second, day, 500_000_000)

    page = search(query, developer, current_only=True)

    assert statuses(page) == {
        "Proyecto A": PublicationStatus.CURRENT,
        "Proyecto A/Tipo 01": PublicationStatus.CURRENT,
        "Proyecto A/Tipo 02": PublicationStatus.CURRENT,
    }
    assert search(query, developer, max_price=400_000_000).total == 1


def test_developer_without_observations_has_no_price(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_unit_type(catalog, add_project(catalog, developer, "Proyecto A"), "Tipo 01")

    assert statuses(search(query, developer)) == {
        "Proyecto A": PublicationStatus.NO_PRICE,
        "Proyecto A/Tipo 01": PublicationStatus.NO_PRICE,
    }
    assert search(query, developer, current_only=True).total == 0


# Media (SPEC 14)


def media_for(
    catalog: SqlCatalogRepository, project_id: UUID, plan_unit: UUID | None = None
) -> None:
    """A cover with its small variant, a second image, a tour, a video and maybe a plan."""
    media = [
        ProjectMedia(
            kind=MediaKind.VIDEO, url="https://www.youtube.com/watch?v=J1X3F0aH4yI", position=0
        ),
        ProjectMedia(kind=MediaKind.IMAGE, url="https://example.com/b.webp", position=1),
        ProjectMedia(kind=MediaKind.TOUR, url="https://visualid-arq.com/x/", position=0),
        ProjectMedia(
            kind=MediaKind.IMAGE,
            url="https://example.com/a.webp",
            position=0,
            thumb_url="https://example.com/a_mini.webp",
            width=1000,
            thumb_width=350,
        ),
    ]
    if plan_unit is not None:
        media += [
            ProjectMedia(
                kind=MediaKind.FLOOR_PLAN,
                url="https://example.com/plan.webp",
                position=0,
                unit_type_id=plan_unit,
                thumb_url="https://example.com/plan_mini.webp",
            ),
            ProjectMedia(
                kind=MediaKind.TOUR,
                url="https://my.matterport.com/show/?m=iqH19cR3bgj",
                position=1,
                unit_type_id=plan_unit,
            ),
        ]
    catalog.replace_project_media(project_id, media)


def test_listing_and_detail_carry_cover_media_and_unit_type_plans(
    query: SqlProjectListingQuery,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Con fotos")
    with_plan = add_unit_type(catalog, project, "Tipo A")
    add_unit_type(catalog, project, "Tipo B")
    add_price(observations, with_plan, 28, 400_000_000)
    media_for(catalog, project.id, plan_unit=with_plan.id)

    [listing] = search(query, developer).items
    detail = query.get_project(project.slug)

    assert detail is not None
    for found in (listing, detail.project):
        assert found.cover_image_url == "https://example.com/a_mini.webp"
        assert [(m.kind, m.url) for m in found.media] == [
            (MediaKind.IMAGE, "https://example.com/a.webp"),
            (MediaKind.IMAGE, "https://example.com/b.webp"),
            (MediaKind.TOUR, "https://visualid-arq.com/x/"),
            (MediaKind.VIDEO, "https://www.youtube.com/watch?v=J1X3F0aH4yI"),
        ]
        tipo_a, tipo_b = found.unit_types
        assert tipo_a.floor_plan is not None
        assert tipo_a.floor_plan.thumb_url == "https://example.com/plan_mini.webp"
        assert tipo_a.tour_url == "https://my.matterport.com/show/?m=iqH19cR3bgj"
        assert (tipo_b.floor_plan, tipo_b.tour_url) == (None, None)
    assert detail.unit_types[0].listing.floor_plan is not None


def test_a_project_without_images_has_no_cover(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = add_project(catalog, developer, "Sin fotos")
    add_unit_type(catalog, project, "Tipo A")
    catalog.replace_project_media(
        project.id,
        [ProjectMedia(kind=MediaKind.TOUR, url="https://visualid-arq.com/x/", position=0)],
    )

    [listing] = search(query, developer).items

    assert listing.cover_image_url is None
    assert [m.kind for m in listing.media] == [MediaKind.TOUR]


def test_media_allowed_false_hides_every_media(
    query: SqlProjectListingQuery,
    session: Session,
    catalog: SqlCatalogRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Retiro pedido")
    unit_type = add_unit_type(catalog, project, "Tipo A")
    media_for(catalog, project.id, plan_unit=unit_type.id)
    session.execute(
        update(DeveloperRow).where(DeveloperRow.id == developer.id).values(media_allowed=False)
    )

    [listing] = search(query, developer).items
    detail = query.get_project(project.slug)

    assert detail is not None
    for found in (listing, detail.project):
        assert (found.media, found.cover_image_url) == ((), None)
        assert [u.floor_plan for u in found.unit_types] == [None]
        assert [u.tour_url for u in found.unit_types] == [None]


@pytest.mark.usefixtures("publication")
def test_a_project_the_developer_no_longer_publishes_has_no_media(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    items = {item.name: item for item in search(query, developer).items}
    for name in ("Retirado", "Vigente"):
        media_for(catalog, items[name].id, plan_unit=items[name].unit_types[0].id)

    items = {item.name: item for item in search(query, developer).items}
    detail = query.get_project(items["Retirado"].slug)

    assert items["Retirado"].media == () and items["Retirado"].cover_image_url is None
    assert items["Retirado"].unit_types[0].floor_plan is None
    assert detail is not None and detail.project.media == ()
    assert items["Vigente"].cover_image_url == "https://example.com/a_mini.webp"


# Catalog status (SPEC 16)


def set_page(
    catalog: SqlCatalogRepository, project: Project, sale_status: SaleStatus, listed_day: int
) -> None:
    catalog.update_project_page(
        project.id,
        sale_status=sale_status,
        housing_class=HousingClass.VIS,
        whatsapp_number="573001112233",
        listed_on=date(2026, 10, listed_day),
    )


@pytest.fixture
def market(
    session: Session,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> dict[str, Project]:
    """Runs on 25 to 29 Oct (28 failed), so the listing and the price cutoffs are 26 and 27 Oct.

    - Normal:   A (2 bedrooms) at 400M today
    - Velvet:   A (3 bedrooms, 60 m²) last priced on 20 Oct at 300M; "Desde" 350M today
    - Viejo:    a "Desde" of 200M last seen on 25 Oct
    - Vendido:  A sold, with a price of 100M today
    - Retirado: A priced today at 90M, but out of the listing since 25 Oct
    - Oficinas: not housing
    """
    for day in (25, 26, 27, 28, 29):
        status = ScrapeRunStatus.FAILED if day == 28 else ScrapeRunStatus.SUCCEEDED
        add_run(session, developer, day, status)
    projects = {
        name: add_project(catalog, developer, name)
        for name in ("Normal", "Velvet", "Viejo", "Vendido", "Retirado", "Oficinas")
    }
    for name, project in projects.items():
        sale_status = {
            "Vendido": SaleStatus.SOLD_OUT,
            "Oficinas": SaleStatus.NOT_HOUSING,
        }.get(name, SaleStatus.SELLING)
        set_page(catalog, project, sale_status, 25 if name == "Retirado" else 29)

    normal = add_unit_type(catalog, projects["Normal"], "A")
    for day in (27, 29):
        add_price(observations, normal, day, 400_000_000)
    velvet = add_unit_type(catalog, projects["Velvet"], "A", private_area_m2="60", bedrooms=3)
    add_price(observations, velvet, 20, 300_000_000)
    add_from_price(session, projects["Velvet"], 28, 349_000_000)
    add_from_price(session, projects["Velvet"], 29, 350_000_000)
    add_from_price(session, projects["Viejo"], 25, 200_000_000)
    sold = add_unit_type(catalog, projects["Vendido"], "A")
    add_price(observations, sold, 29, 100_000_000)
    catalog.update_unit_type_sold_on(sold.id, date(2026, 10, 29))
    add_price(observations, add_unit_type(catalog, projects["Retirado"], "A"), 29, 90_000_000)
    return projects


@pytest.mark.usefixtures("market")
def test_project_status_follows_the_page_the_listing_and_the_from_price(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = search(query, developer)
    assert {item.name: item.status for item in page.items} == {
        "Normal": ProjectStatus.CURRENT,
        "Velvet": ProjectStatus.CURRENT,
        "Viejo": ProjectStatus.NOT_PUBLISHED,
        "Vendido": ProjectStatus.SOLD_OUT,
        "Retirado": ProjectStatus.WITHDRAWN,
    }  # and never the offices
    velvet = next(item for item in page.items if item.name == "Velvet")
    assert velvet.from_price == FromPrice(350_000_000, date(2026, 10, 29), current=True)
    assert (velvet.housing_class, velvet.whatsapp_number) == (HousingClass.VIS, "573001112233")
    assert [unit.status for unit in velvet.unit_types] == [PublicationStatus.NOT_PUBLISHED]
    sold = next(item for item in page.items if item.name == "Vendido")
    assert [unit.status for unit in sold.unit_types] == [PublicationStatus.SOLD]


@pytest.mark.usefixtures("market")
@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"current_only": True}, ["Normal", "Velvet"]),
        ({"max_price": 360_000_000}, ["Retirado", "Velvet"]),
        ({"max_price": 360_000_000, "current_only": True}, ["Velvet"]),
        ({"max_price": 340_000_000, "current_only": True}, []),  # not its old 300M
        ({"min_price": 360_000_000, "current_only": True}, ["Normal"]),
        ({"min_bedrooms": 3, "current_only": True}, ["Velvet"]),
        ({"min_bedrooms": 4, "current_only": True}, []),
        ({"max_area": Decimal(55), "current_only": True}, ["Normal"]),
    ],
)
def test_a_project_without_current_unit_types_is_found_by_its_from_price(
    query: SqlProjectListingQuery,
    developer: Developer,
    filters: dict[str, int | Decimal | bool],
    expected: list[str],
) -> None:
    page = search(query, developer, ProjectSort.NAME, **filters)
    assert (names(page), page.total) == (expected, len(expected))
    for item in page.items:
        if item.name == "Velvet":
            assert item.unit_types == []


@pytest.mark.usefixtures("market")
def test_the_from_price_sorts_a_project_without_current_unit_types(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    page = search(query, developer, sort=ProjectSort.PRICE, current_only=True)
    assert names(page) == ["Velvet", "Normal"]


@pytest.mark.usefixtures("market")
def test_developers_count_only_what_is_on_the_market(
    query: SqlProjectListingQuery, developer: Developer
) -> None:
    counts = {summary.slug: summary.projects for summary in query.list_developers()}
    assert counts[developer.slug] == 3  # Normal, Velvet and Viejo


def test_the_detail_of_a_page_that_is_not_housing_says_so(
    query: SqlProjectListingQuery, market: dict[str, Project]
) -> None:
    detail = query.get_project(market["Oficinas"].slug)
    assert detail is not None
    assert detail.project.sale_status is SaleStatus.NOT_HOUSING


def test_a_withdrawn_project_shows_no_media_and_a_sold_out_one_does(
    query: SqlProjectListingQuery, catalog: SqlCatalogRepository, market: dict[str, Project]
) -> None:
    image = ProjectMedia(kind=MediaKind.IMAGE, url="https://example.com/a.jpg", position=0)
    for name in ("Retirado", "Vendido"):
        catalog.replace_project_media(market[name].id, [image])
    shown = {name: query.get_project(market[name].slug) for name in ("Retirado", "Vendido")}
    assert {name: len(d.project.media) for name, d in shown.items() if d} == {
        "Retirado": 0,
        "Vendido": 1,
    }
