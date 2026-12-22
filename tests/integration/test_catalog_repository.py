"""Integration tests for SqlCatalogRepository."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sobreplano.domain.catalog import (
    Developer,
    GeoPoint,
    HousingClass,
    Municipality,
    Project,
    SaleStatus,
    UnitType,
)
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.domain.pricing import ProjectPriceObservation
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.project_price_repository import SqlProjectPriceRepository

pytestmark = pytest.mark.integration


def test_developer_round_trip(catalog: SqlCatalogRepository, developer: Developer) -> None:
    assert catalog.get_developer_by_slug(developer.slug) == developer


def test_unknown_slugs_return_none(catalog: SqlCatalogRepository) -> None:
    assert catalog.get_developer_by_slug("no-existe") is None
    assert catalog.get_project_by_slug("no-existe") is None


def test_project_round_trip(catalog: SqlCatalogRepository, project: Project) -> None:
    assert catalog.get_project_by_slug(project.slug) == project


def test_project_without_location_round_trip_and_later_located(
    catalog: SqlCatalogRepository, developer: Developer
) -> None:
    project = Project(
        id=uuid4(),
        developer_id=developer.id,
        name="Ezzenti",
        slug=f"proj-{uuid4().hex[:8]}",
        municipality=Municipality.MEDELLIN,
        neighborhood="Calasanz",
        location=None,
        source_url="https://example.com/ezzenti",
    )
    catalog.add_project(project)
    assert catalog.get_project_by_slug(project.slug) == project

    located = GeoPoint(lat=6.2731, lon=-75.5871)
    catalog.update_project_location(project.id, located)
    assert catalog.get_project_by_slug(project.slug) == replace(project, location=located)


def test_source_url_is_updated(catalog: SqlCatalogRepository, project: Project) -> None:
    moved = "https://example.com/proyecto-vivienda/antioquia/bello/moved/"
    catalog.update_project_source_url(project.id, moved)
    assert catalog.get_project_by_slug(project.slug) == replace(project, source_url=moved)
    assert catalog.get_project_by_source_url(moved) == replace(project, source_url=moved)


def test_unit_types_are_listed_by_name(
    catalog: SqlCatalogRepository, project: Project, unit_type: UnitType
) -> None:
    other = UnitType(
        id=uuid4(),
        project_id=project.id,
        name="Tipo 0",
        private_area_m2=None,
        built_area_m2=Decimal("70.00"),
        bedrooms=3,
        bathrooms=2,
    )
    catalog.add_unit_type(other)
    assert catalog.list_unit_types(project.id) == [other, unit_type]


def test_unit_types_of_another_project_are_not_listed(
    catalog: SqlCatalogRepository, unit_type: UnitType
) -> None:
    assert catalog.list_unit_types(uuid4()) == []
    assert catalog.list_unit_types(unit_type.project_id) == [unit_type]


# Media (SPEC 14)

IMAGE = ProjectMedia(
    kind=MediaKind.IMAGE,
    url="https://example.com/a.webp",
    position=0,
    thumb_url="https://example.com/a_mini.webp",
    width=1000,
    thumb_width=350,
)


def test_media_allowed_round_trips(catalog: SqlCatalogRepository, developer: Developer) -> None:
    assert developer.media_allowed
    hidden = replace(developer, id=uuid4(), slug=f"dev-{uuid4().hex[:8]}", media_allowed=False)
    catalog.add_developer(hidden)
    assert catalog.get_developer_by_slug(hidden.slug) == hidden


def test_replace_project_media_deletes_and_inserts(
    catalog: SqlCatalogRepository, project: Project, unit_type: UnitType
) -> None:
    plan = ProjectMedia(
        kind=MediaKind.FLOOR_PLAN,
        url="https://example.com/plan.webp",
        position=0,
        unit_type_id=unit_type.id,
    )
    assert catalog.replace_project_media(project.id, [IMAGE, plan]) == 0
    assert catalog.replace_project_media(project.id, [IMAGE]) == 2
    assert catalog.replace_project_media(project.id, []) == 1


@pytest.mark.parametrize(
    "item",
    [
        replace(IMAGE, url="http://example.com/a.webp"),
        replace(IMAGE, url="javascript:alert(1)"),
        replace(IMAGE, url="https://example.com/" + "a" * 500),
        replace(IMAGE, thumb_url="http://example.com/a.webp"),
        replace(IMAGE, position=-1),
        replace(IMAGE, width=0),
        ProjectMedia(kind=MediaKind.FLOOR_PLAN, url="https://example.com/p.webp", position=0),
        ProjectMedia(
            kind=MediaKind.VIDEO,
            url="https://www.youtube.com/watch?v=J1X3F0aH4yI",
            position=0,
            thumb_url="https://example.com/t.webp",
        ),
    ],
)
def test_the_table_refuses_unsafe_media(
    session: Session, catalog: SqlCatalogRepository, project: Project, item: ProjectMedia
) -> None:
    with pytest.raises(IntegrityError), session.begin_nested():
        catalog.replace_project_media(project.id, [item])


def test_the_local_test_server_is_the_only_http_allowed(
    catalog: SqlCatalogRepository, project: Project
) -> None:
    local = replace(IMAGE, url="http://127.0.0.1:4410/a.webp", thumb_url=None)
    assert catalog.replace_project_media(project.id, [local]) == 0


def test_a_unit_type_gets_one_floor_plan(
    session: Session, catalog: SqlCatalogRepository, project: Project, unit_type: UnitType
) -> None:
    plans = [
        ProjectMedia(
            kind=MediaKind.FLOOR_PLAN,
            url=f"https://example.com/plan-{i}.webp",
            position=i,
            unit_type_id=unit_type.id,
        )
        for i in range(2)
    ]
    with pytest.raises(IntegrityError), session.begin_nested():
        catalog.replace_project_media(project.id, plans)


def test_page_status_and_listing_day_are_updated(
    catalog: SqlCatalogRepository, project: Project
) -> None:
    catalog.update_project_page(
        project.id,
        sale_status=SaleStatus.LAUNCH,
        housing_class=HousingClass.VIS_VIP,
        whatsapp_number="573001112233",
        listed_on=date(2026, 12, 20),
    )
    expected = replace(
        project,
        sale_status=SaleStatus.LAUNCH,
        housing_class=HousingClass.VIS_VIP,
        whatsapp_number="573001112233",
        last_listed_on=date(2026, 12, 20),
    )
    assert catalog.get_project_by_slug(project.slug) == expected

    today = date(2026, 12, 21)
    catalog.mark_projects_listed(project.developer_id, ["https://example.com/other"], today)
    catalog.mark_projects_listed(uuid4(), [project.source_url], today)
    assert catalog.get_project_by_slug(project.slug) == expected
    catalog.mark_projects_listed(project.developer_id, [project.source_url], today)
    assert catalog.get_project_by_slug(project.slug) == replace(expected, last_listed_on=today)


def test_sold_day_and_rooms_of_a_unit_type_are_updated(
    catalog: SqlCatalogRepository, unit_type: UnitType
) -> None:
    catalog.update_unit_type_sold_on(unit_type.id, date(2026, 12, 21))
    catalog.update_unit_type_rooms(unit_type.id, bedrooms=1, bathrooms=None)
    assert catalog.list_unit_types(unit_type.project_id) == [
        replace(unit_type, sold_on=date(2026, 12, 21), bedrooms=1, bathrooms=None)
    ]


def test_a_project_has_one_price_a_day(session: Session, project: Project) -> None:
    prices = SqlProjectPriceRepository(session)
    price = ProjectPriceObservation(
        id=uuid4(),
        project_id=project.id,
        price_cop=619_800_000,
        observed_at=datetime(2026, 12, 21, 11, tzinfo=UTC),
        observed_on=date(2026, 12, 21),
        source_url="https://example.com/velvet",
    )
    assert prices.add(price)
    assert not prices.add(replace(price, id=uuid4(), price_cop=1))
    assert prices.add(replace(price, id=uuid4(), observed_on=date(2026, 12, 22)))
