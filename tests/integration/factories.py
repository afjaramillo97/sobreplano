"""Helpers that persist catalog rows and observations for integration tests."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session

from sobreplano.domain.catalog import Developer, GeoPoint, Municipality, Project, UnitType
from sobreplano.domain.pricing import (
    ObservationSource,
    PriceObservation,
    ProjectPriceObservation,
)
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.db.project_price_repository import SqlProjectPriceRepository
from sobreplano.infrastructure.db.scrape_run_repository import SqlScrapeRunRepository

# The seed only has Envigado projects, so these two municipalities start empty in every test.
MUNICIPALITY = Municipality.ITAGUI
OTHER_MUNICIPALITY = Municipality.CALDAS
LOCATION = GeoPoint(lat=6.1735, lon=-75.5925)


def add_project(
    catalog: SqlCatalogRepository,
    developer: Developer,
    name: str,
    municipality: Municipality = MUNICIPALITY,
    location: GeoPoint | None = LOCATION,
) -> Project:
    project = Project(
        id=uuid4(),
        developer_id=developer.id,
        name=name,
        slug=f"proj-{uuid4().hex[:8]}",
        municipality=municipality,
        neighborhood=None,
        location=location,
        source_url="https://example.com/proyecto",
    )
    catalog.add_project(project)
    return project


def add_unit_type(
    catalog: SqlCatalogRepository,
    project: Project,
    name: str,
    private_area_m2: str | None = "50.00",
    built_area_m2: str | None = None,
    bedrooms: int | None = 2,
) -> UnitType:
    unit_type = UnitType(
        id=uuid4(),
        project_id=project.id,
        name=name,
        private_area_m2=Decimal(private_area_m2) if private_area_m2 else None,
        built_area_m2=Decimal(built_area_m2) if built_area_m2 else None,
        bedrooms=bedrooms,
        bathrooms=2,
    )
    catalog.add_unit_type(unit_type)
    return unit_type


def add_price(
    observations: SqlPriceObservationRepository,
    unit_type: UnitType,
    day: int,
    price_cop: int,
    source: ObservationSource = ObservationSource.MANUAL,
) -> None:
    observations.add(
        PriceObservation(
            id=uuid4(),
            unit_type_id=unit_type.id,
            price_cop=price_cop,
            observed_at=datetime(2026, 10, day, 15, 0, tzinfo=UTC),
            observed_on=date(2026, 10, day),
            source=source,
            source_url="https://example.com/proyecto",
        )
    )


def add_from_price(session: Session, project: Project, day: int, price_cop: int) -> None:
    """The project's own "Desde" on a day of October 2026."""
    SqlProjectPriceRepository(session).add(
        ProjectPriceObservation(
            id=uuid4(),
            project_id=project.id,
            price_cop=price_cop,
            observed_at=datetime(2026, 10, day, 15, 0, tzinfo=UTC),
            observed_on=date(2026, 10, day),
            source_url="https://example.com/proyecto",
        )
    )


def add_run(
    session: Session,
    developer: Developer,
    day: int,
    status: ScrapeRunStatus = ScrapeRunStatus.SUCCEEDED,
) -> None:
    """A finished scraper run on a day of October 2026."""
    runs = SqlScrapeRunRepository(session)
    run = runs.start(developer.id, date(2026, 10, day))
    runs.finish(replace(run, status=status, finished_at=datetime(2026, 10, day, 11, tzinfo=UTC)))
