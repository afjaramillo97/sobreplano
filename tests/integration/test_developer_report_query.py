"""The monthly report's numbers over Postgres (SPEC 16)."""

from datetime import UTC, date, datetime, time
from uuid import uuid4

import pytest
from factories import add_from_price, add_project, add_unit_type
from sqlalchemy import insert, update
from sqlalchemy.orm import Session

from sobreplano.domain.catalog import Developer, Project, SaleStatus
from sobreplano.domain.developer_report import DeveloperReport, Month
from sobreplano.domain.events import EventKind
from sobreplano.domain.pricing import ObservationSource, PriceObservation
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.developer_report_query import SqlDeveloperReportSource
from sobreplano.infrastructure.db.models import ProjectEventsDailyRow, ProjectRow
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)

pytestmark = pytest.mark.integration

OCTOBER = Month.parse("2026-10")


def events(session: Session, project: Project, day: date, kind: EventKind, count: int) -> None:
    session.flush()
    values = {"project_id": project.id, "day": day, "kind": kind, "count": count}
    session.execute(insert(ProjectEventsDailyRow).values(values))


def report_of(session: Session, developer: Developer, month: Month = OCTOBER) -> DeveloperReport:
    session.flush()
    reports = SqlDeveloperReportSource(session).reports(month)
    return next(report for report in reports if report.slug == developer.slug)


def test_totals_go_by_month_project_and_developer(
    session: Session, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    torre = add_project(catalog, developer, "Torre")
    quiet = add_project(catalog, developer, "Sin visitas")
    other = Developer(uuid4(), "Otra", f"dev-{uuid4().hex[:8]}", "https://example.com")
    catalog.add_developer(other)
    theirs = add_project(catalog, other, "Ajeno")
    events(session, torre, date(2026, 9, 30), EventKind.VIEW, 5)
    events(session, torre, date(2026, 10, 1), EventKind.VIEW, 2)
    events(session, torre, date(2026, 10, 31), EventKind.VIEW, 1)
    events(session, torre, date(2026, 10, 31), EventKind.SITE, 4)
    events(session, torre, date(2026, 11, 1), EventKind.VIEW, 9)
    events(session, theirs, date(2026, 10, 5), EventKind.VIEW, 7)

    report = report_of(session, developer)
    [project] = report.projects
    assert project.slug == torre.slug
    assert project.counts == {EventKind.VIEW: 3, EventKind.SITE: 4}
    assert project.previous == {EventKind.VIEW: 5}
    assert report.has_previous
    assert quiet.slug not in {p.slug for p in report.projects}
    assert report_of(session, other).total(EventKind.VIEW) == 7


def test_the_first_month_counted_has_nothing_before(
    session: Session, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    torre = add_project(catalog, developer, "Torre")
    events(session, torre, date(2026, 10, 2), EventKind.VIEW, 1)
    assert not report_of(session, developer).has_previous


def test_prices_and_changes_of_the_month_also_against_the_last_of_the_month_before(
    session: Session,
    catalog: SqlCatalogRepository,
    observations: SqlPriceObservationRepository,
    developer: Developer,
) -> None:
    torre = add_project(catalog, developer, "Torre")
    unit = add_unit_type(catalog, torre, "Tipo A")
    for observed_on, price in (
        (date(2026, 9, 30), 300_000_000),
        (date(2026, 10, 1), 310_000_000),
        (date(2026, 10, 2), 310_000_000),
        (date(2026, 11, 1), 320_000_000),
    ):
        observations.add(
            PriceObservation(
                id=uuid4(),
                unit_type_id=unit.id,
                price_cop=price,
                observed_at=datetime.combine(observed_on, time(17), UTC),
                observed_on=observed_on,
                source=ObservationSource.MANUAL,
                source_url="https://example.com/proyecto",
            )
        )
    session.flush()
    add_from_price(session, torre, 5, 290_000_000)
    add_from_price(session, torre, 6, 280_000_000)

    report = report_of(session, developer)
    assert report.observed_prices == 4
    changes = [
        (c.unit_type, c.observed_on, c.before_cop, c.after_cop) for c in report.price_changes
    ]
    assert changes == [
        ("Tipo A", date(2026, 10, 1), 300_000_000, 310_000_000),
        (None, date(2026, 10, 6), 290_000_000, 280_000_000),
    ]


def test_listed_projects_leave_out_the_withdrawn_before_and_what_is_not_housing(
    session: Session, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    created = date(2026, 9, 1)
    for name, listed, status in (
        ("Publicado", date(2026, 10, 3), SaleStatus.SELLING),
        ("Retirado antes", date(2026, 9, 20), SaleStatus.SELLING),
        ("Locales", date(2026, 10, 3), SaleStatus.NOT_HOUSING),
    ):
        project = add_project(catalog, developer, name)
        session.flush()
        session.execute(
            update(ProjectRow)
            .where(ProjectRow.id == project.id)
            .values(last_listed_on=listed, sale_status=status, created_at=created)
        )
    session.expire_all()
    assert report_of(session, developer).listed_projects == 1
