"""Integration: who gets an alert, about what, and only once (SPEC 17b)."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from factories import add_auth_user, add_price, add_project, add_run, add_unit_type
from sqlalchemy import text
from sqlalchemy.orm import Session

from sobreplano.application.following import Unsubscribe, whole_catalog
from sobreplano.application.send_alerts import BOGOTA, SendAlerts, SendReport, SendShadowAlerts
from sobreplano.domain.alerts import (
    AlertFrequency,
    AlertPreferences,
    PauseReason,
    Review,
    SavedSearch,
)
from sobreplano.domain.catalog import Developer, Project
from sobreplano.domain.changes import Change, ChangeKind, HoldReason, state_of
from sobreplano.domain.consent import ALERTS, ConsentChannel, ConsentEvent, SubjectKind
from sobreplano.domain.errors import MailError
from sobreplano.domain.mail import Email
from sobreplano.domain.search import SearchCriteria
from sobreplano.infrastructure.db.account_repository import SqlAccountRepository
from sobreplano.infrastructure.db.alert_recipient_query import SqlAlertRecipientQuery
from sobreplano.infrastructure.db.catalog_change_repository import (
    SqlAlertSendRepository,
    SqlCatalogChangeRepository,
)
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.consent_repository import SqlConsentRepository
from sobreplano.infrastructure.db.follow_repository import (
    SqlAlertPreferencesRepository,
    SqlFollowRepository,
    SqlSavedSearchRepository,
)
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday

pytestmark = pytest.mark.integration

HASH = "a" * 64
# The changes are dated by the test, in January 2026: what the database's clock dates (a withdrawal,
# a release) then comes after all of them, as it would.
SUNDAY, MONDAY, TUESDAY = (datetime(2026, 1, day, 13, 23, tzinfo=UTC) for day in (18, 19, 20))
HOLIDAY = datetime(2026, 1, 12, 13, 23, tzinfo=UTC)
FOLLOWED = datetime(2026, 1, 2, tzinfo=UTC)


class Town:
    """The accounts, what they follow, and the emails that left."""

    def __init__(self, session: Session, developer: Developer) -> None:
        self.session, self.developer = session, developer
        self.emails: list[Email] = []
        self.commits_before_sending: list[int] = []
        self.commits = 0
        self.refuse: str | None = None
        self.changes = SqlCatalogChangeRepository(session)
        self.catalog = SqlCatalogRepository(session)
        self.preferences = SqlAlertPreferencesRepository(session)
        self.velvet = add_project(self.catalog, developer, "Velvet")

    def send(self, email: Email) -> None:
        self.commits_before_sending.append(self.commits)
        if self.refuse is not None and email.to == self.refuse:
            raise MailError("SES refused the email: MessageRejected")
        self.emails.append(email)

    def commit(self) -> None:
        self.commits += 1
        self.session.flush()

    def person(self, email: str, *projects: Project, granted: bool | None = True) -> UUID:
        user = add_auth_user(self.session, email=email)
        SqlAccountRepository(self.session).add(user, "Ana")
        if granted is not None:
            SqlConsentRepository(self.session).add(consent(user, granted))
            # The event table only takes inserts, so its trigger rests while the date is set.
            self.backdate("consent_events", "subject_ref", user, FOLLOWED)
        for project in projects:
            SqlFollowRepository(self.session).follow(user, project.slug)
        self.backdate("followed_projects", "user_id", user, FOLLOWED)
        return user

    def daily(self, email: str, *projects: Project) -> UUID:
        """Someone who asked for the daily email: without a choice, it is the weekly one."""
        user = self.person(email, *projects)
        self.preferences.save(user, AlertPreferences(frequency=AlertFrequency.DAILY))
        return user

    def backdate(self, table: str, column: str, key: UUID, at: datetime) -> None:
        self.session.execute(text("SET LOCAL session_replication_role = replica"))
        self.session.execute(
            text(f"UPDATE {table} SET created_at = :at WHERE {column} = :key"),  # noqa: S608
            {"at": at, "key": key},
        )
        self.session.execute(text("SET LOCAL session_replication_role = origin"))

    def change(self, at: datetime, old: int, new: int, held: HoldReason | None = None) -> None:
        kind = ChangeKind.PRICE_DOWN if new < old else ChangeKind.PRICE_UP
        change = Change(
            project_id=self.velvet.id,
            slug=self.velvet.slug,
            project="Velvet",
            developer_slug=self.developer.slug,
            day=at.date(),
            kind=kind,
            unit_id=self.unit,
            unit="A",
            area_m2=Decimal("62.00"),
            old_price_cop=old * 1_000_000,
            new_price_cop=new * 1_000_000,
            held=held,
        )
        before = {row[0] for row in self.session.execute(text("SELECT id FROM project_changes"))}
        self.changes.add([change])
        for row in self.session.execute(text("SELECT id FROM project_changes")).all():
            if row[0] not in before:
                self.backdate("project_changes", "id", row[0], at)

    @property
    def unit(self) -> UUID:
        found = self.session.scalar(
            text("SELECT id FROM unit_types WHERE project_id = :p"), {"p": self.velvet.id}
        )
        return found or add_unit_type(self.catalog, self.velvet, "A", "62.00").id

    def run(
        self, now: datetime, is_holiday: Callable[[date], bool] = is_colombian_holiday
    ) -> SendReport:
        return SendAlerts(
            recipients=SqlAlertRecipientQuery(self.session),
            follows=SqlFollowRepository(self.session),
            searches=SqlSavedSearchRepository(self.session),
            changes=self.changes,
            sends=SqlAlertSendRepository(self.session),
            listings=SqlProjectListingQuery(self.session),
            is_holiday=is_holiday,
            mailer=self,
            link_key=b"key",
            commit=self.commit,
        )(now)

    def shadow(self, now: datetime) -> list[str]:
        """The subjects of the owner's copies of that morning."""
        self.emails.clear()
        sent = SendShadowAlerts(self.changes, is_colombian_holiday, self)(now)
        assert sent == len(self.emails)
        return [email.subject.replace("\u00a0", " ") for email in self.emails]

    def to(self) -> list[str | None]:
        return [email.to for email in self.emails]


def consent(user: UUID, granted: bool) -> ConsentEvent:
    return ConsentEvent(
        subject_ref=user,
        purpose_code=ALERTS,
        purpose_version=1,
        granted=granted,
        age_confirmed=True,
        notice_version=1,
        notice_hash=HASH,
        policy_version=4,
        channel=ConsentChannel.WEB,
        locale="es",
        subject_kind=SubjectKind.USER,
    )


@pytest.fixture
def town(session: Session, developer: Developer) -> Town:
    session.execute(
        text(
            "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on)"
            " VALUES ('alerts', 1, 'active', :hashes, current_date)"
            " ON CONFLICT (code, version) DO UPDATE SET notice_hashes = excluded.notice_hashes"
        ),
        {"hashes": json.dumps({"es": HASH, "en": "b" * 64})},
    )
    return Town(session, developer)


def test_who_never_chose_gets_only_the_weekly_email(town: Town) -> None:
    ana = town.person("ana@example.com", town.velvet)
    assert town.preferences.get(ana) is None
    town.change(datetime(2026, 1, 14, 12, tzinfo=UTC), 310, 298)
    for day in (14, 15, 16, 17):
        assert town.run(datetime(2026, 1, day, 13, 23, tzinfo=UTC)) == SendReport()
    assert town.run(MONDAY) == SendReport(sent=1)
    town.change(MONDAY + timedelta(hours=1), 298, 305)
    assert town.run(TUESDAY) == SendReport()


def test_one_email_a_day_claimed_before_it_leaves(town: Town) -> None:
    town.daily("ana@example.com", town.velvet)
    town.change(MONDAY - timedelta(hours=1), 310, 298)
    assert town.run(MONDAY) == SendReport(sent=1)
    assert town.commits_before_sending == [1]
    [email] = town.emails
    assert email.subject.startswith("Velvet bajó a") and "List-Unsubscribe" in email.headers
    assert town.run(MONDAY + timedelta(minutes=5)) == SendReport()
    town.change(MONDAY + timedelta(hours=1), 298, 305)
    assert town.run(MONDAY + timedelta(hours=2)) == SendReport()
    assert town.run(TUESDAY) == SendReport(sent=1)
    assert "305.000.000" in town.emails[1].text and "310.000.000" not in town.emails[1].text


def test_nothing_leaves_on_a_sunday_or_a_holiday_and_it_waits(town: Town) -> None:
    town.daily("ana@example.com", town.velvet)
    town.change(HOLIDAY - timedelta(hours=1), 310, 298)
    assert town.run(HOLIDAY) == SendReport()
    assert town.run(HOLIDAY + timedelta(days=1)) == SendReport(sent=1)
    town.change(SUNDAY - timedelta(hours=1), 298, 290)
    assert town.run(SUNDAY) == SendReport()
    assert town.run(MONDAY) == SendReport(sent=1)


def test_only_who_said_yes_and_follows_it(session: Session, town: Town) -> None:
    town.person("yes@example.com", town.velvet)
    town.person("never-asked@example.com", town.velvet, granted=None)
    town.person("refused@example.com", town.velvet, granted=False)
    town.person("follows-nothing@example.com")
    silent = town.person("no-projects@example.com", town.velvet)
    town.preferences.save(silent, AlertPreferences(projects=False))
    town.person("bounced@example.com", town.velvet)
    town.preferences.pause("bounced@example.com", PauseReason.BOUNCE)
    left = town.person("left@example.com", town.velvet)
    assert Unsubscribe(SqlConsentRepository(session))(left)
    town.change(MONDAY - timedelta(hours=1), 310, 298)
    town.run(MONDAY)
    assert town.to() == ["yes@example.com"]


def test_nothing_from_before_following_or_resuming(town: Town) -> None:
    town.change(FOLLOWED - timedelta(days=1), 320, 310)
    town.daily("ana@example.com", town.velvet)
    back = town.person("back@example.com", town.velvet)
    resumed = MONDAY - timedelta(minutes=30)
    daily = AlertFrequency.DAILY
    town.preferences.save(back, AlertPreferences(frequency=daily, resumed_at=resumed))
    assert town.run(MONDAY - timedelta(days=2)) == SendReport()
    town.change(MONDAY - timedelta(hours=1), 310, 298)
    town.run(MONDAY)
    assert town.to() == ["ana@example.com"]


def test_the_weekly_email_covers_the_week_with_its_net_changes(town: Town) -> None:
    ana = town.person("ana@example.com", town.velvet)
    town.preferences.save(ana, AlertPreferences(frequency=AlertFrequency.WEEKLY))
    town.change(datetime(2026, 1, 14, 12, tzinfo=UTC), 310, 298)
    assert town.run(datetime(2026, 1, 15, 13, 23, tzinfo=UTC)) == SendReport()
    town.change(datetime(2026, 1, 16, 12, tzinfo=UTC), 298, 290)
    assert town.run(MONDAY) == SendReport(sent=1)
    text_ = town.emails[0].text
    assert "310.000.000" in text_ and "290.000.000" in text_ and "298.000.000" not in text_


def test_a_price_that_moved_and_returned_in_the_week_is_not_in_the_weekly_email(
    town: Town,
) -> None:
    town.person("ana@example.com", town.velvet)
    town.change(datetime(2026, 1, 14, 12, tzinfo=UTC), 310, 298)
    town.change(datetime(2026, 1, 16, 12, tzinfo=UTC), 298, 310)
    assert town.run(MONDAY) == SendReport()


def test_a_held_change_leaves_only_once_released(town: Town) -> None:
    town.daily("ana@example.com", town.velvet)
    town.change(MONDAY - timedelta(hours=1), 100, 126, HoldReason.BIG_MOVE)
    assert town.run(MONDAY) == SendReport()
    [held] = [s for s in town.changes.held() if s.change.project_id == town.velvet.id]
    town.changes.review(held.id, Review.RELEASED)
    later = datetime.now(UTC) + timedelta(days=1)
    if later.astimezone(BOGOTA).weekday() == 6:
        later += timedelta(days=1)
    assert town.run(later, lambda _day: False) == SendReport(sent=1)


def test_a_refused_email_does_not_stop_the_others_nor_is_repeated(town: Town) -> None:
    for name in ("ana", "luis", "sara"):
        town.person(f"{name}@example.com", town.velvet)
    town.refuse = "luis@example.com"
    town.change(MONDAY - timedelta(hours=1), 310, 298)
    assert town.run(MONDAY) == SendReport(sent=2, failed=1)
    town.refuse = None
    assert town.run(MONDAY) == SendReport()


def test_a_search_tells_what_it_found_if_it_still_matches(session: Session, town: Town) -> None:
    ana = town.person("ana@example.com")
    unit = add_unit_type(town.catalog, town.velvet, "A", "62.00")
    add_run(session, town.developer, 1)
    add_price(SqlPriceObservationRepository(session), unit, 1, 245_000_000)
    [listing] = [
        p
        for p in whole_catalog(SqlProjectListingQuery(session))
        if p.name == "Velvet" and p.developer_slug == town.developer.slug
    ]
    photo = state_of(listing, date(2026, 10, 1))
    told = [replace(u, told_price_cop=245_000_000) for u in photo.units]
    town.changes.save_photos([replace(photo, units=tuple(told))])
    searches = SqlSavedSearchRepository(session)
    for name, price in (("Hasta 250", 250), ("Hasta 200", 200)):
        criteria = SearchCriteria(developer=town.developer.slug, price_max=price * 1_000_000)
        search = searches.add(SavedSearch(uuid4(), ana, name, criteria), [])
        searches.add_match(search.id, town.velvet.id)
        town.backdate("saved_search_matches", "search_id", search.id, MONDAY - timedelta(hours=1))
    assert town.run(MONDAY) == SendReport(sent=1)
    [email] = town.emails
    assert "Velvet cumple tu búsqueda «Hasta 250»" in email.subject
    assert "Hasta 200" not in email.text


def morning(day: int) -> datetime:
    return datetime(2026, 1, day, 13, 23, tzinfo=UTC)


def test_the_week_opens_in_shadow_with_both_copies(town: Town) -> None:
    # Told on Wednesday and on Friday; the weekly copy joins them.
    town.change(morning(14) - timedelta(hours=1), 310, 298)
    assert town.shadow(morning(14)) == ["[Sombra] Velvet bajó a $ 298.000.000"]
    assert town.shadow(morning(15)) == []
    town.change(morning(16) - timedelta(hours=1), 298, 290)
    assert town.shadow(MONDAY) == ["[Sombra semanal] Velvet bajó a $ 290.000.000"]
    assert "310.000.000" in town.emails[0].text and "298.000.000" not in town.emails[0].text
    town.change(MONDAY - timedelta(hours=1), 290, 280)
    assert town.shadow(MONDAY) == [
        "[Sombra] Velvet bajó a $ 280.000.000",
        "[Sombra semanal] Velvet bajó a $ 280.000.000",
    ]
    assert town.shadow(TUESDAY) == []


def test_after_a_holiday_monday_the_weekly_copy_leaves_on_tuesday(town: Town) -> None:
    # Monday 12 is a holiday, and the week before opened on Monday 5.
    town.change(morning(5) - timedelta(hours=1), 320, 310)
    town.change(morning(7) - timedelta(hours=1), 310, 298)
    assert town.shadow(HOLIDAY) == []
    assert town.shadow(morning(13)) == ["[Sombra semanal] Velvet bajó a $ 298.000.000"]
    # What the previous weekly copy told is not told again.
    assert "320.000.000" not in town.emails[0].text
    # The next one counts from that Tuesday, not from the Monday.
    assert town.shadow(MONDAY) == []


def test_a_week_that_ends_as_it_began_has_no_weekly_copy(town: Town) -> None:
    assert town.shadow(MONDAY) == []
    town.change(morning(14) - timedelta(hours=1), 310, 298)
    town.change(morning(16) - timedelta(hours=1), 298, 310)
    assert town.shadow(MONDAY) == []
