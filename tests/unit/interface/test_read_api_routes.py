"""Contract of the read API routes with an in-memory query: no database, no mocks."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from sobreplano.domain.catalog import GeoPoint, HousingClass, Municipality, SaleStatus
from sobreplano.domain.listings import (
    DeveloperSummary,
    FromPrice,
    LatestPrice,
    PricePoint,
    ProjectDetail,
    ProjectFilters,
    ProjectListing,
    ProjectPage,
    ProjectSort,
    PublicationStatus,
    UnitTypeDetail,
    UnitTypeListing,
)
from sobreplano.domain.pricing import ObservationSource
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.api.dependencies import get_project_listing_query
from sobreplano.interface.api.main import create_app
from sobreplano.interface.api.rate_limit import limit_detail, limit_list

FIRST = PricePoint(date(2026, 10, 28), 716_500_000, ObservationSource.MANUAL)
LAST = PricePoint(date(2026, 11, 3), 716_500_000, ObservationSource.SCRAPER)
UNIT = UnitTypeListing(
    id=uuid4(),
    name="Tipo 02",
    private_area_m2=Decimal("54.98"),
    built_area_m2=None,
    bedrooms=2,
    bathrooms=2,
    latest_price=LatestPrice(LAST.price_cop, LAST.observed_on, LAST.source),
    first_price=FIRST,
    status=PublicationStatus.CURRENT,
)
PROJECT = ProjectListing(
    id=uuid4(),
    slug="axis-ciudad-peldar",
    name="AXIS - Ciudad Peldar",
    developer_name="Constructora Capital",
    developer_slug="constructora-capital",
    municipality=Municipality.ENVIGADO,
    neighborhood="Las Vegas",
    location=GeoPoint(lat=6.1735, lon=-75.5925),
    source_url="https://example.com/axis",
    unit_types=[UNIT],
    sale_status=SaleStatus.LAUNCH,
    housing_class=HousingClass.NO_VIS,
    from_price=FromPrice(619_800_000, date(2026, 11, 3), current=True),
    whatsapp_number="573001112233",
)


class FakeQuery:
    """Answers with one fixed project and records the filters it receives."""

    def __init__(self) -> None:
        self.filters: ProjectFilters | None = None
        self.sort: ProjectSort | None = None

    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage:
        self.filters, self.sort = filters, sort
        return ProjectPage(items=[PROJECT], total=1)

    def get_project(self, slug: str) -> ProjectDetail | None:
        if slug == "vivaltta":
            offices = replace(PROJECT, slug=slug, sale_status=SaleStatus.NOT_HOUSING)
            return ProjectDetail(offices, [])
        if slug != PROJECT.slug:
            return None
        return ProjectDetail(PROJECT, [UnitTypeDetail(UNIT, [FIRST, LAST])])

    def list_developers(self) -> list[DeveloperSummary]:
        return [DeveloperSummary("constructora-capital", "Constructora Capital", "https://c", 25)]


@pytest.fixture
def fake() -> FakeQuery:
    return FakeQuery()


@pytest.fixture
def client(fake: FakeQuery) -> Iterator[TestClient]:
    app = create_app(Settings(database_url="postgresql+psycopg://unused@127.0.0.1:1/unused"))
    app.dependency_overrides[get_project_listing_query] = lambda: fake
    # Rate limits have their own tests (test_rate_limit.py).
    app.dependency_overrides[limit_list] = lambda: None
    app.dependency_overrides[limit_detail] = lambda: None
    with TestClient(app) as client:
        yield client


def test_detail_matches_the_contract(client: TestClient) -> None:
    response = client.get("/projects/axis-ciudad-peldar")

    assert response.status_code == 200
    body = response.json()
    assert body["developer"] == {"name": "Constructora Capital", "slug": "constructora-capital"}
    assert body["location"] == {"lat": 6.1735, "lon": -75.5925}
    [unit] = body["unit_types"]
    assert unit["first_price"] == {
        "price_cop": 716_500_000,
        "observed_on": "2026-10-28",
        "source": "manual",
    }
    assert unit["change_since_first_pct"] == 0.0
    assert unit["status"] == "current"
    assert body["status"] == "current"
    assert (body["sale_status"], body["housing_class"]) == ("launch", "no_vis")
    assert body["from_price"] == {
        "price_cop": 619_800_000,
        "observed_on": "2026-11-03",
        "current": True,
    }
    assert body["whatsapp_number"] == "573001112233"
    assert unit["history"] == [
        {"observed_on": "2026-10-28", "price_cop": 716_500_000, "source": "manual"},
        {"observed_on": "2026-11-03", "price_cop": 716_500_000, "source": "scraper"},
    ]


def test_unknown_slug_is_404(client: TestClient) -> None:
    response = client.get("/projects/no-existe")

    assert response.status_code == 404
    assert response.json() == {"detail": "project not found"}


def test_a_page_that_is_not_housing_is_410(client: TestClient) -> None:
    response = client.get("/projects/vivaltta")

    assert response.status_code == 410
    assert response.json() == {"detail": "not a housing project"}


@pytest.mark.parametrize("slug", ["NO_VALIDO", "con_guion_bajo", "a" * 81, "Mayuscula"])
def test_badly_formed_slug_is_422(client: TestClient, slug: str) -> None:
    assert client.get(f"/projects/{slug}").status_code == 422


def test_listing_exposes_first_price_and_change(client: TestClient) -> None:
    [item] = client.get("/projects").json()["items"]

    [unit] = item["unit_types"]
    assert unit["first_price"]["observed_on"] == "2026-10-28"
    assert unit["change_since_first_pct"] == 0.0
    assert "history" not in unit


def test_listing_passes_filters_and_sort_to_the_query(client: TestClient, fake: FakeQuery) -> None:
    response = client.get(
        "/projects",
        params={
            "developer": "constructora-capital",
            "max_price": 500_000_000,
            "min_bedrooms": 2,
            "min_area": "40.5",
            "sort": "price",
            "municipality": "envigado",
        },
    )

    assert response.status_code == 200
    assert fake.sort == ProjectSort.PRICE
    assert fake.filters == ProjectFilters(
        municipality=Municipality.ENVIGADO,
        developer="constructora-capital",
        max_price=500_000_000,
        min_bedrooms=2,
        min_area=Decimal("40.5"),
    )


@pytest.mark.parametrize(
    "params",
    [
        {"min_price": 900_000_000, "max_price": 100_000_000},
        {"min_area": 80, "max_area": 40},
        {"min_price": 0},
        {"min_bedrooms": -1},
        {"max_area": 0},
        {"sort": "rise"},
    ],
)
def test_invalid_filters_are_422(client: TestClient, params: dict[str, int | str]) -> None:
    assert client.get("/projects", params=params).status_code == 422


def test_developers_matches_the_contract(client: TestClient) -> None:
    response = client.get("/developers")

    assert response.status_code == 200
    assert response.json() == [
        {
            "slug": "constructora-capital",
            "name": "Constructora Capital",
            "website_url": "https://c",
            "projects": 25,
        }
    ]


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 51}, {"offset": -1}, {"offset": 1001}],
)
def test_pagination_out_of_bounds_gives_422(client: TestClient, params: dict[str, int]) -> None:
    assert client.get("/projects", params=params).status_code == 422


def test_pagination_edges_are_accepted_and_the_default_page_is_20(
    client: TestClient, fake: FakeQuery
) -> None:
    assert client.get("/projects", params={"limit": 50, "offset": 1000}).status_code == 200
    assert client.get("/projects").json()["limit"] == 20


def test_docs_are_on_by_default(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 200


def test_docs_can_be_turned_off() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://unused@127.0.0.1:1/unused", api_docs_enabled=False
    )
    with TestClient(create_app(settings)) as off:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert off.get(path).status_code == 404
        assert off.get("/robots.txt").status_code == 200  # not part of the docs


def test_robots_txt_disallows_everything(client: TestClient) -> None:
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == "User-agent: *\nDisallow: /\n"
    assert "/robots.txt" not in client.get("/openapi.json").json()["paths"]


def test_listing_exposes_the_status_of_projects_and_unit_types(client: TestClient) -> None:
    [item] = client.get("/projects").json()["items"]

    assert item["status"] == "current"
    assert [unit["status"] for unit in item["unit_types"]] == ["current"]


def test_listing_lists_every_project_unless_current_only(
    client: TestClient, fake: FakeQuery
) -> None:
    client.get("/projects")
    assert fake.filters == ProjectFilters()

    client.get("/projects", params={"current_only": "true"})
    assert fake.filters == ProjectFilters(current_only=True)


def test_status_is_an_enum_in_the_contract(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]

    assert schemas["PublicationStatus"]["enum"] == ["current", "sold", "not_published", "no_price"]
    assert schemas["ProjectStatus"]["enum"] == [
        "sold_out",
        "withdrawn",
        "current",
        "not_published",
        "no_price",
    ]
    for model, enum in (
        ("UnitTypeOut", "PublicationStatus"),
        ("UnitTypeDetailOut", "PublicationStatus"),
        ("ProjectOut", "ProjectStatus"),
        ("ProjectDetailOut", "ProjectStatus"),
    ):
        assert schemas[model]["properties"]["status"] == {"$ref": f"#/components/schemas/{enum}"}, (
            model
        )
        assert "status" in schemas[model]["required"], model
