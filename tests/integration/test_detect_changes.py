"""Integration: the daily detection over Postgres, the owner's review and the shadow email."""

from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from factories import (
    add_auth_user,
    add_from_price,
    add_price,
    add_project,
    add_run,
    add_unit_type,
)
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from sobreplano.application.detect_changes import (
    DetectCatalogChanges,
    DetectionReport,
    ReviewHeldChanges,
)
from sobreplano.application.send_alerts import BOGOTA, SendShadowAlerts
from sobreplano.domain.alerts import Review, SavedSearch
from sobreplano.domain.catalog import Developer, SaleStatus, UnitType
from sobreplano.domain.changes import ChangeKind, HoldReason
from sobreplano.domain.mail import Email
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.domain.search import SearchCriteria
from sobreplano.infrastructure.db.account_repository import SqlAccountRepository
from sobreplano.infrastructure.db.catalog_change_repository import SqlCatalogChangeRepository
from sobreplano.infrastructure.db.catalog_health_query import SqlCatalogHealthSource
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.follow_repository import SqlSavedSearchRepository
from sobreplano.infrastructure.db.models import ProjectRow
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery

pytestmark = pytest.mark.integration

M = 1_000_000


def a_working_day() -> datetime:
    """Now, or tomorrow on a Sunday: the database stamps the changes with the real clock."""
    now = datetime.now(BOGOTA)
    return now + timedelta(days=1) if now.weekday() == 6 else now


class Outbox:
    def __init__(self) -> None:
        self.emails: list[Email] = []

    def send(self, email: Email) -> None:
        self.emails.append(email)


class Days:
    """The scraper and the detection of one developer, day by day of October 2026."""

    def __init__(self, session: Session, developer: Developer) -> None:
        self.session, self.developer, self.outbox = session, developer, Outbox()
        self.catalog = SqlCatalogRepository(session)
        self.prices = SqlPriceObservationRepository(session)
        self.changes = SqlCatalogChangeRepository(session)
        self.searches = SqlSavedSearchRepository(session)

    def unit(self, name: str, area: str = "62.00") -> UnitType:
        return add_unit_type(
            self.catalog, add_project(self.catalog, self.developer, name), "A", area
        )

    def scrape(self, day: int, prices: dict[UUID, float], units: list[UnitType]) -> None:
        add_run(self.session, self.developer, day)
        for unit in units:
            if unit.id in prices:
                add_price(self.prices, unit, day, round(prices[unit.id] * M))

    def detect(self, day: int) -> DetectionReport:
        return DetectCatalogChanges(
            SqlProjectListingQuery(self.session),
            SqlCatalogHealthSource(self.session),
            self.changes,
            self.searches,
            self.outbox,
        )(date(2026, 10, day))

    def day(self, day: int, prices: dict[UnitType, float]) -> DetectionReport:
        self.scrape(day, {u.id: p for u, p in prices.items()}, list(prices))
        return self.detect(day)

    def shadow(self, now: datetime) -> int:
        return SendShadowAlerts(self.changes, lambda _day: False, self.outbox)(now)


@pytest.fixture
def days(session: Session, developer: Developer) -> Days:
    # The seed's own runs and photos stay out: only this developer has runs in October.
    return Days(session, developer)


def kinds(report: DetectionReport) -> list[ChangeKind]:
    return [change.kind for change in report.changes]


def test_the_first_photo_tells_nothing_and_a_repeated_detection_neither(days: Days) -> None:
    unit = days.unit("Velvet")
    first = days.day(1, {unit: 310})
    assert days.developer.slug in first.developers and first.changes == ()
    days.day(2, {unit: 298})
    assert kinds(days.day(3, {unit: 298})) == [ChangeKind.PRICE_DOWN]
    again = days.detect(3)
    assert days.developer.slug not in again.developers and again.changes == ()


def test_a_failed_run_detects_nothing_of_that_developer(session: Session, days: Days) -> None:
    unit = days.unit("Velvet")
    days.day(1, {unit: 310})
    days.day(2, {unit: 298})
    add_run(session, days.developer, 3, ScrapeRunStatus.FAILED)
    assert days.detect(3).developers == ()
    # The photo of the 2nd is still the one to compare with.
    assert kinds(days.day(4, {unit: 298})) == [ChangeKind.PRICE_DOWN]


def test_a_jump_of_26_percent_waits_for_the_owner_and_leaves_once_released(days: Days) -> None:
    unit = days.unit("Velvet")
    days.day(1, {unit: 100})
    days.day(2, {unit: 126})
    report = days.day(3, {unit: 126})
    assert [c.held for c in report.changes] == [HoldReason.BIG_MOVE]
    [email] = days.outbox.emails
    assert "1 cambio retenido" in email.subject and "Velvet" in email.text

    now = a_working_day()
    assert days.shadow(now) == 0
    review = ReviewHeldChanges(days.changes)
    assert review.waiting(days.developer.slug) == list(report.changes)
    assert review(days.developer.slug, date(2026, 10, 3), Review.RELEASED) == list(report.changes)
    assert review.waiting(days.developer.slug) == []
    # On a Monday the weekly copy goes too.
    assert days.shadow(now) >= 1
    assert days.outbox.emails[1].subject.startswith("[Sombra] Velvet subió a")
    assert days.day(4, {unit: 126}).changes == ()


def test_a_discarded_change_is_forgotten(days: Days) -> None:
    unit = days.unit("Velvet")
    days.day(1, {unit: 100})
    days.day(2, {unit: 30})
    days.day(3, {unit: 30})
    ReviewHeldChanges(days.changes)(days.developer.slug, date(2026, 10, 3), Review.DISCARDED)
    assert days.shadow(a_working_day()) == 0
    # Neither again nor when the price is right once more.
    assert days.day(4, {unit: 30}).changes == ()
    assert days.day(5, {unit: 100}).changes == ()
    assert days.day(6, {unit: 100}).changes == ()


def test_the_shadow_email_never_leaves_on_a_holiday(session: Session, days: Days) -> None:
    unit = days.unit("Velvet")
    days.day(1, {unit: 310})
    days.day(2, {unit: 298})
    days.day(3, {unit: 298})
    send = SendShadowAlerts(days.changes, lambda _day: True, days.outbox)
    assert send(a_working_day()) == 0 and days.outbox.emails == []


def test_a_price_that_comes_back_says_when_it_was_last_seen(days: Days) -> None:
    # Bulevar Verde, 68 m²: the developer goes between the same prices.
    unit = days.unit("Bulevar Verde", "68.00")
    prices = [435.7, 435.7, 412.6, 412.6, 435.7, 435.7, 407.9, 435.7, 412.6, 412.6]
    for day, price in enumerate(prices, start=1):
        days.day(day, {unit: price})
    told = [
        (stored.change.day.day, stored.change.new_price_cop, stored.change.had_it_on)
        for stored in days.changes.available_since(datetime(2026, 1, 1, tzinfo=BOGOTA))
        if stored.change.unit_id == unit.id
    ]
    assert told == [
        (4, 412_600_000, None),
        (6, 435_700_000, date(2026, 10, 2)),
        (10, 412_600_000, date(2026, 10, 4)),
    ]


def test_the_date_is_of_the_last_observation_even_of_a_price_never_told(days: Days) -> None:
    unit = days.unit("Velvet")
    for day, price in enumerate([310, 298, 310, 298, 298], start=1):
        days.day(day, {unit: price})
    assert days.shadow(a_working_day()) >= 1
    email = days.outbox.emails[0]
    assert "volvió a $\u00a0298.000.000, el precio que tenía el 2 oct (" in email.text


def test_the_from_price_and_each_unit_type_look_at_their_own_history(
    session: Session, days: Days
) -> None:
    project = add_project(days.catalog, days.developer, "Velvet")
    unit = add_unit_type(days.catalog, project, "A", "62.00")
    for day, own in enumerate([600, 590, 590, 600, 600], start=1):
        add_run(session, days.developer, day)
        add_from_price(session, project, day, own * M)
        # The unit type had 590 on another day: it says nothing about the project's price.
        add_price(days.prices, unit, day, 700 * M)
        days.detect(day)
    stored = days.changes.available_since(datetime(2026, 1, 1, tzinfo=BOGOTA))
    found = [
        (s.change.new_price_cop, s.change.had_it_on)
        for s in stored
        if s.change.project_id == project.id
    ]
    assert found == [(590 * M, None), (600 * M, date(2026, 10, 1))]


def test_a_return_and_its_untold_departure_are_both_discarded(session: Session, days: Days) -> None:
    units = [days.unit(name) for name in ("Arista", "Mazzi", "Velvet")]
    ids = [unit.project_id for unit in units]

    def sale(status: SaleStatus) -> None:
        session.execute(update(ProjectRow).where(ProjectRow.id.in_(ids)).values(sale_status=status))

    prices = dict.fromkeys(units, 300.0)
    days.day(1, prices)
    sale(SaleStatus.SOLD_OUT)
    days.day(2, prices)
    gone = days.day(3, prices)
    assert {c.held for c in gone.changes} == {HoldReason.MANY_LEAVING} and len(gone.changes) == 3
    # The owner lets one go, so its return is news; nobody knows the other two had left.
    told = next(s for s in days.changes.held() if s.change.project_id == ids[0])
    days.changes.review(told.id, Review.RELEASED)

    sale(SaleStatus.SELLING)
    days.day(4, prices)
    back = days.day(5, prices)
    assert [(c.kind, c.project_id) for c in back.changes] == [(ChangeKind.BACK, ids[0])]
    assert not [s for s in days.changes.held() if s.change.project_id in ids]
    assert days.day(6, prices).changes == ()


def save_search(session: Session, days: Days, criteria: SearchCriteria) -> UUID:
    user = add_auth_user(session)
    SqlAccountRepository(session).add(user, "Ana")
    search = SavedSearch(uuid4(), user, "Mi búsqueda", criteria)
    return days.searches.add(search, []).id


def found(session: Session, search: UUID) -> list[str]:
    rows = session.scalars(
        text(
            "SELECT p.name FROM saved_search_matches m JOIN projects p ON p.id = m.project_id"
            " WHERE m.search_id = :id ORDER BY p.name"
        ),
        {"id": search},
    )
    return list(rows)


def test_a_search_finds_what_starts_to_match_once_two_runs_agree(
    session: Session, days: Days
) -> None:
    velvet, arista = days.unit("Velvet"), days.unit("Arista", "80.00")
    criteria = SearchCriteria(developer=days.developer.slug, price_max=250 * M)
    search = save_search(session, days, criteria)
    days.day(1, {velvet: 260, arista: 400})
    days.day(2, {velvet: 245, arista: 240})
    assert found(session, search) == []
    # Arista fell 40 %: it waits for the owner, in the search too.
    report = days.day(3, {velvet: 245, arista: 240})
    assert (report.matches, found(session, search)) == (1, ["Velvet"])
    assert days.day(4, {velvet: 245, arista: 240}).matches == 0

    ReviewHeldChanges(days.changes)(days.developer.slug, date(2026, 10, 3), Review.RELEASED)
    days.day(5, {velvet: 245, arista: 240})
    assert found(session, search) == ["Arista", "Velvet"]


def test_a_new_project_reaches_a_search_on_its_second_run(session: Session, days: Days) -> None:
    velvet = days.unit("Velvet")
    search = save_search(session, days, SearchCriteria(developer=days.developer.slug))
    days.day(1, {velvet: 260})
    assert found(session, search) == []
    days.day(2, {velvet: 260})
    assert found(session, search) == ["Velvet"]


def test_a_project_known_to_a_search_that_leaves_and_returns_is_told_once(
    session: Session, days: Days
) -> None:
    velvet, other = days.unit("Velvet"), days.unit("Arista")
    user = add_auth_user(session)
    SqlAccountRepository(session).add(user, "Ana")
    criteria = SearchCriteria(developer=days.developer.slug, price_max=250 * M)
    days.day(1, {velvet: 240, other: 400})
    search = days.searches.add(
        SavedSearch(uuid4(), user, "Hasta 250", criteria), [velvet.project_id]
    ).id

    # A price of one day takes nothing out, nor does the first day of a real one.
    days.day(2, {velvet: 270, other: 400})
    days.day(3, {velvet: 240, other: 400})
    assert days.searches.matches()[search] == {velvet.project_id: True}
    days.day(4, {velvet: 270, other: 400})
    days.day(5, {velvet: 270, other: 400})
    assert search not in days.searches.matches()

    days.day(6, {velvet: 245, other: 400})
    assert days.day(7, {velvet: 245, other: 400}).matches == 1
    assert days.searches.matches()[search] == {velvet.project_id: False}
    # Told once: neither leaving nor returning again changes it.
    for day, price in ((8, 270), (9, 270), (10, 245), (11, 245)):
        assert days.day(day, {velvet: price, other: 400}).matches == 0
    assert days.searches.matches()[search] == {velvet.project_id: False}


def test_a_project_that_only_lost_its_price_is_not_forgotten_by_a_search(
    session: Session, days: Days
) -> None:
    velvet, other = days.unit("Velvet"), days.unit("Arista")
    user = add_auth_user(session)
    SqlAccountRepository(session).add(user, "Ana")
    days.day(1, {velvet: 240, other: 400})
    search = days.searches.add(
        SavedSearch(
            uuid4(), user, "Todo", SearchCriteria(developer=days.developer.slug, price_max=250 * M)
        ),
        [velvet.project_id],
    ).id
    for day in range(2, 8):
        days.day(day, {other: 400})
    for day in (8, 9):
        assert days.day(day, {velvet: 240, other: 400}).matches == 0
    assert days.searches.matches()[search] == {velvet.project_id: True}


def test_the_projects_own_from_price_is_told(session: Session, days: Days) -> None:
    project = add_project(days.catalog, days.developer, "Velvet")
    for day, price in ((1, 619_800_000), (2, 605_000_000), (3, 605_000_000)):
        add_run(session, days.developer, day)
        add_from_price(session, project, day, price)
        report = days.detect(day)
    assert kinds(report) == [ChangeKind.PRICE_DOWN]  # pyright: ignore[reportPossiblyUnboundVariable]
