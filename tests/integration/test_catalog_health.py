"""The weekly health report over Postgres (SPEC 16), with the case that made it: Velvet."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from factories import (
    add_from_price,
    add_price,
    add_project,
    add_run,
    add_unit_type,
)
from sqlalchemy import update
from sqlalchemy.orm import Session

from sobreplano.application.catalog_health import ReportCatalogHealth
from sobreplano.domain.catalog import Developer, HousingClass, Project, SaleStatus
from sobreplano.domain.catalog_health import Finding, HealthReport
from sobreplano.domain.errors import MailError
from sobreplano.domain.events import EventKind, SiteEventKind
from sobreplano.domain.mail import Email
from sobreplano.domain.regulations import MinimumWage
from sobreplano.infrastructure.db.catalog_health_query import (
    SqlCatalogHealthSource,
    SqlCatalogSnapshotRepository,
)
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.models import ProjectRow
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.db.project_event_repository import SqlProjectEventRepository
from sobreplano.infrastructure.db.site_event_repository import SqlSiteEventRepository

pytestmark = pytest.mark.integration

TODAY = date(2026, 10, 21)


class FakeMailer:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[Email] = []
        self._error = error

    def send(self, email: Email) -> None:
        if self._error:
            raise self._error
        self.sent.append(email)


class FixedWage:
    def get_wage(self, year: int) -> MinimumWage | None:
        return MinimumWage(year, 1_750_905, "Decreto 1", "https://example.com")


@pytest.fixture
def developer(session: Session) -> Developer:
    developer = Developer(uuid4(), "Ejemplo", f"dev-{uuid4().hex[:8]}", "https://example.com")
    SqlCatalogRepository(session).add_developer(developer)
    for day in (17, 18, 19, 20, 21):
        add_run(session, developer, day)
    return developer


def listed(session: Session, project: Project, **values: object) -> None:
    session.flush()
    changes = {"last_listed_on": TODAY, **values}
    session.execute(update(ProjectRow).where(ProjectRow.id == project.id).values(changes))


def report(session: Session, today: date = TODAY, mailer: FakeMailer | None = None) -> HealthReport:
    return ReportCatalogHealth(
        SqlCatalogHealthSource(session),
        SqlCatalogSnapshotRepository(session),
        FixedWage(),
        SqlSiteEventRepository(session),
        mailer or FakeMailer(),
    ).run(today)


def of(findings: list[Finding], project: Project) -> list[str]:
    # The seed's projects may be in the same database.
    return [finding.detail for finding in findings if finding.slug == project.slug]


def test_a_listed_project_whose_prices_stopped_is_reported_velvet(
    session: Session, developer: Developer
) -> None:
    catalog = SqlCatalogRepository(session)
    prices = SqlPriceObservationRepository(session)
    velvet = add_project(catalog, developer, "Velvet")
    add_price(prices, add_unit_type(catalog, velvet, "Tipo A"), 17, 619_800_000)
    fine = add_project(catalog, developer, "Al día")
    add_price(prices, add_unit_type(catalog, fine, "Tipo A"), 20, 400_000_000)
    saved = add_project(catalog, developer, "Con desde del proyecto")
    add_price(prices, add_unit_type(catalog, saved, "Tipo A"), 17, 500_000_000)
    add_from_price(session, saved, 21, 495_000_000)
    for project in (velvet, fine, saved):
        listed(session, project)

    mailer = FakeMailer()
    found = report(session, mailer=mailer)

    assert of(found.without_price, velvet) == ["último precio el 2026-10-17, 4 corridas sin precio"]
    assert of(found.without_price, fine) == []  # one missed run is not yet a finding
    assert of(found.without_price, saved) == []  # its own "Desde" counts
    [email] = mailer.sent
    assert "Velvet: último precio el 2026-10-17" in email.text


def test_a_launch_without_price_is_reported_until_14_runs_and_then_no_more(
    session: Session, developer: Developer
) -> None:
    catalog = SqlCatalogRepository(session)
    prices = SqlPriceObservationRepository(session)
    for day in range(8, 17):  # 14 runs with the fixture's five
        add_run(session, developer, day)
    never = add_project(catalog, developer, "Nunca")
    fresh = add_project(catalog, developer, "Recién llegado")
    long_ago = add_project(catalog, developer, "Reserva")
    add_price(prices, add_unit_type(catalog, long_ago, "Tipo A"), 7, 2_905_200_000)
    lost = add_project(catalog, developer, "Perdió el precio")
    add_price(prices, add_unit_type(catalog, lost, "Tipo A"), 17, 700_000_000)
    for project, first_day in ((never, 8), (fresh, 20), (long_ago, 7), (lost, 7)):
        seen = datetime(2026, 10, first_day, 11, tzinfo=UTC)
        listed(session, project, sale_status=SaleStatus.LAUNCH, created_at=seen)

    found = report(session)
    assert of(found.without_price, never) == []
    assert of(found.without_price, fresh) == ["nunca le hemos visto un precio"]
    assert of(found.without_price, long_ago) == []
    assert of(found.without_price, lost) == ["último precio el 2026-10-17, 4 corridas sin precio"]


def test_sold_and_withdrawn_projects_are_not_expected_to_have_prices(
    session: Session, developer: Developer
) -> None:
    catalog = SqlCatalogRepository(session)
    sold = add_project(catalog, developer, "Vendido", location=None)
    listed(session, sold, sale_status=SaleStatus.SOLD_OUT)
    withdrawn = add_project(catalog, developer, "Retirado", location=None)
    listed(session, withdrawn, last_listed_on=date(2026, 10, 17))

    found = report(session)
    for project in (sold, withdrawn):
        assert of(found.without_price, project) == []
        assert of(found.without_location, project) == []


def test_missing_data_and_a_vis_price_over_the_cap(session: Session, developer: Developer) -> None:
    catalog = SqlCatalogRepository(session)
    prices = SqlPriceObservationRepository(session)
    project = add_project(catalog, developer, "VIS cara", location=None)
    # The 2026 cap is 150 x 1.750.905 = 262.635.750 COP.
    add_price(prices, add_unit_type(catalog, project, "Tope"), 21, 262_635_750)
    add_price(prices, add_unit_type(catalog, project, "Pasa", bedrooms=None), 21, 262_635_751)
    listed(session, project, housing_class=HousingClass.VIS)

    found = report(session)
    assert of(found.without_location, project) == ["no sale en el mapa"]
    assert of(found.without_rooms, project) == ["sin habitaciones: Pasa"]
    assert of(found.over_vis_cap, project) == ["dice VIS y pasa el tope: Pasa (262.635.751 COP)"]


def test_the_second_report_tells_what_changed_since_the_first(
    session: Session, developer: Developer
) -> None:
    catalog = SqlCatalogRepository(session)
    project = add_project(catalog, developer, "Cambia")
    listed(session, project, sale_status=SaleStatus.LAUNCH)
    first = report(session, date(2026, 10, 14))
    assert of(first.changes, project) == []

    listed(session, project, sale_status=SaleStatus.SELLING, housing_class=HousingClass.VIS)
    second = report(session)
    assert second.compared_with == date(2026, 10, 14)
    assert of(second.changes, project) == [
        "estado de venta: launch → selling",
        "VIS: unknown → vis",
    ]


def test_a_failed_email_keeps_no_snapshot(session: Session, developer: Developer) -> None:
    with pytest.raises(MailError):
        report(session, mailer=FakeMailer(MailError("SES refused the email")))
    assert SqlCatalogSnapshotRepository(session).latest_before(date(2026, 10, 22)) is None


def test_the_accounts_of_the_seven_days_before_are_told_by_reason(
    session: Session, developer: Developer
) -> None:
    project = add_project(SqlCatalogRepository(session), developer, "Vista")
    session.flush()
    views, site = SqlProjectEventRepository(session), SqlSiteEventRepository(session)
    first, last = date(2026, 10, 14), date(2026, 10, 20)
    for day in (first, last, TODAY, date(2026, 10, 13)):  # the last two fall outside
        for _ in range(10):
            views.count(project.slug, EventKind.VIEW, day)
        views.count(project.slug, EventKind.SITE, day)
        site.count(SiteEventKind.AUTH_PROMPT, "advisor_quota", day)
        site.count(SiteEventKind.ACCOUNT_CREATED, "advisor_quota", day)
        site.count(SiteEventKind.SIGN_IN_METHOD, "email", day)

    totals = site.totals(first, last)
    assert totals.project_views == 20
    assert totals.of(SiteEventKind.AUTH_PROMPT, "advisor_quota") == 2
    assert totals.of(SiteEventKind.AUTH_PROMPT, "header") == 0

    mailer = FakeMailer()
    report(session, mailer=mailer)
    [email] = mailer.sent
    assert "Cuentas del 2026-10-14 al 2026-10-20" in email.text
    assert (
        "- Cupo del asesor: 2 invitaciones, 2 cuentas, 100,0 por cada 1.000 vistas de fichas"
        in email.text
    )
    assert "Cuentas con Google: 0; con código por correo: 2" in email.html
