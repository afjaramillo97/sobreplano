"""Integration tests for GET /projects."""

from uuid import UUID

import pytest
from factories import (
    MUNICIPALITY,
    OTHER_MUNICIPALITY,
    add_price,
    add_project,
    add_unit_type,
)
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from sobreplano.domain.catalog import Developer
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)

pytestmark = pytest.mark.integration


def test_listing_matches_the_contract(
    client: TestClient,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "AXIS - Ciudad Peldar")
    unit_type = add_unit_type(catalog, project, "Tipo 02", private_area_m2="54.98")
    add_price(observations, unit_type, 28, 716_500_000)

    response = client.get("/projects", params={"municipality": MUNICIPALITY})

    assert response.status_code == 200
    body = response.json()
    assert (body["total"], body["limit"], body["offset"]) == (1, 20, 0)
    [item] = body["items"]
    assert item["slug"] == project.slug
    assert item["developer"] == {"name": developer.name, "slug": developer.slug}
    assert item["municipality"] == "itagui"
    assert item["location"] == {"lat": 6.1735, "lon": -75.5925}
    [unit] = item["unit_types"]
    assert unit["private_area_m2"] == 54.98  # a JSON number, not a string
    assert unit["built_area_m2"] is None
    assert unit["latest_price"] == {
        "price_cop": 716_500_000,
        "observed_on": "2026-10-28",
        "source": "manual",
    }
    assert unit["price_per_m2_cop"] == round(716_500_000 / 54.98)
    assert unit["area_basis"] == "private"
    assert unit["status"] == "current"
    assert item["status"] == "current"


def test_unit_type_without_price_has_null_price_fields(
    client: TestClient, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_unit_type(catalog, add_project(catalog, developer, "Proyecto A"), "Tipo 01")

    [item] = client.get("/projects", params={"municipality": MUNICIPALITY}).json()["items"]

    [unit] = item["unit_types"]
    assert unit["latest_price"] is None
    assert unit["price_per_m2_cop"] is None
    assert unit["status"] == "no_price"
    assert item["status"] == "no_price"


def test_project_without_location_has_null_location(
    client: TestClient, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_project(catalog, developer, "Ezzenti", location=None)

    [item] = client.get("/projects", params={"municipality": MUNICIPALITY}).json()["items"]

    assert item["location"] is None


def test_municipality_filter(
    client: TestClient, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    add_project(catalog, developer, "Proyecto A")
    add_project(catalog, developer, "Proyecto B", municipality=OTHER_MUNICIPALITY)

    body = client.get("/projects", params={"municipality": OTHER_MUNICIPALITY}).json()

    assert body["total"] == 1
    assert [item["name"] for item in body["items"]] == ["Proyecto B"]


def test_pagination_echoes_limit_and_offset(
    client: TestClient, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    for name in ("Proyecto A", "Proyecto B", "Proyecto C"):
        add_project(catalog, developer, name)

    body = client.get(
        "/projects", params={"municipality": MUNICIPALITY, "limit": 2, "offset": 1}
    ).json()

    assert (body["total"], body["limit"], body["offset"]) == (3, 2, 1)
    assert [item["name"] for item in body["items"]] == ["Proyecto B", "Proyecto C"]


@pytest.mark.parametrize(
    "params",
    [
        {"municipality": "nope"},
        {"limit": 0},
        {"limit": 51},
        {"offset": 1001},
        {"offset": -1},
    ],
)
def test_invalid_query_params_give_422(client: TestClient, params: dict[str, str | int]) -> None:
    assert client.get("/projects", params=params).status_code == 422


def test_openapi_lists_every_route(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert sorted(paths) == [
        "/advisor/chat",
        "/advisor/chat/stream",
        "/alerts/unsubscribe",
        "/consents",
        "/developers",
        "/events",
        "/health",
        "/me",
        "/me/alerts",
        "/me/export",
        "/me/finances",
        "/me/follows",
        "/me/follows/{slug}",
        "/me/notes",
        "/me/notes/{note_id}",
        "/me/permissions/{purpose}",
        "/me/profile",
        "/me/searches",
        "/me/searches/{search_id}",
        "/minimum-wages",
        "/projects",
        "/projects/{slug}",
        "/regulations",
    ]


def test_detail_filters_and_developers_end_to_end(
    client: TestClient,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "AXIS - Ciudad Peldar")
    unit_type = add_unit_type(catalog, project, "Tipo 02", private_area_m2="54.98")
    add_price(observations, unit_type, 26, 700_000_000)
    add_price(observations, unit_type, 28, 721_000_000)

    detail = client.get(f"/projects/{project.slug}").json()
    [unit] = detail["unit_types"]
    assert [point["price_cop"] for point in unit["history"]] == [700_000_000, 721_000_000]
    assert unit["first_price"]["observed_on"] == "2026-10-26"
    assert unit["change_since_first_pct"] == 3.0

    cheap = client.get("/projects", params={"developer": developer.slug, "max_price": 710_000_000})
    assert cheap.json()["total"] == 0
    found = client.get("/projects", params={"developer": developer.slug, "max_price": 800_000_000})
    assert [item["slug"] for item in found.json()["items"]] == [project.slug]

    summaries = {item["slug"]: item for item in client.get("/developers").json()}
    assert summaries[developer.slug]["projects"] == 1


def test_retired_project_keeps_its_page_and_leaves_current_only(
    client: TestClient,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    # The developer observed on 26, 27 and 28 Oct: its cutoff is 26 Oct.
    retired = add_project(catalog, developer, "Retirado")
    add_price(observations, add_unit_type(catalog, retired, "Tipo 01"), 25, 300_000_000)
    current = add_unit_type(catalog, add_project(catalog, developer, "Vigente"), "Tipo 01")
    for day in (26, 27, 28):
        add_price(observations, current, day, 400_000_000)
    params = {"developer": developer.slug}

    everything = client.get("/projects", params=params).json()
    only_current = client.get("/projects", params={**params, "current_only": "true"}).json()
    detail = client.get(f"/projects/{retired.slug}")

    assert {item["name"]: item["status"] for item in everything["items"]} == {
        "Retirado": "not_published",
        "Vigente": "current",
    }
    assert [item["name"] for item in only_current["items"]] == ["Vigente"]
    assert only_current["total"] == 1
    assert detail.status_code == 200
    assert detail.json()["status"] == "not_published"
    [unit] = detail.json()["unit_types"]
    assert unit["status"] == "not_published"
    assert unit["latest_price"]["price_cop"] == 300_000_000
    assert [point["observed_on"] for point in unit["history"]] == ["2026-10-25"]


def add_media(catalog: SqlCatalogRepository, project_id: UUID, unit_type_id: UUID) -> None:
    catalog.replace_project_media(
        project_id,
        [
            ProjectMedia(
                kind=MediaKind.IMAGE,
                url="https://example.com/a.webp",
                position=0,
                thumb_url="https://example.com/a_mini.webp",
                width=1000,
                thumb_width=350,
            ),
            ProjectMedia(
                kind=MediaKind.VIDEO, url="https://www.youtube.com/watch?v=J1X3F0aH4yI", position=0
            ),
            ProjectMedia(
                kind=MediaKind.FLOOR_PLAN,
                url="https://example.com/plan.webp",
                position=0,
                unit_type_id=unit_type_id,
            ),
            ProjectMedia(
                kind=MediaKind.TOUR,
                url="https://my.matterport.com/show/?m=iqH19cR3bgj",
                position=0,
                unit_type_id=unit_type_id,
            ),
        ],
    )


def test_listing_and_detail_carry_the_media_contract(
    client: TestClient,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Con fotos")
    unit_type = add_unit_type(catalog, project, "Tipo A")
    add_price(observations, unit_type, 28, 400_000_000)
    add_media(catalog, project.id, unit_type.id)

    [item] = client.get("/projects", params={"developer": developer.slug}).json()["items"]
    detail = client.get(f"/projects/{project.slug}").json()

    for body in (item, detail):
        assert body["cover_image_url"] == "https://example.com/a_mini.webp"
        assert body["media"] == [
            {
                "kind": "image",
                "url": "https://example.com/a.webp",
                "thumb_url": "https://example.com/a_mini.webp",
                "width": 1000,
                "thumb_width": 350,
            },
            {
                "kind": "video",
                "url": "https://www.youtube.com/watch?v=J1X3F0aH4yI",
                "thumb_url": None,
                "width": None,
                "thumb_width": None,
            },
        ]
        [unit] = body["unit_types"]
        assert unit["floor_plan"] == {
            "kind": "floor_plan",
            "url": "https://example.com/plan.webp",
            "thumb_url": None,
            "width": None,
            "thumb_width": None,
        }
        assert unit["tour_url"] == "https://my.matterport.com/show/?m=iqH19cR3bgj"


def test_media_allowed_false_empties_media_in_listing_and_detail(
    client: TestClient,
    session: Session,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    project = add_project(catalog, developer, "Retiro pedido")
    unit_type = add_unit_type(catalog, project, "Tipo A")
    add_price(observations, unit_type, 28, 400_000_000)
    add_media(catalog, project.id, unit_type.id)
    # What docs/deploy.md tells to run when a developer asks to take its images down.
    session.execute(
        text("UPDATE developers SET media_allowed = false WHERE slug = :slug"),
        {"slug": developer.slug},
    )

    [item] = client.get("/projects", params={"developer": developer.slug}).json()["items"]
    detail = client.get(f"/projects/{project.slug}").json()

    for body in (item, detail):
        assert (body["media"], body["cover_image_url"]) == ([], None)
        assert [(u["floor_plan"], u["tour_url"]) for u in body["unit_types"]] == [(None, None)]
