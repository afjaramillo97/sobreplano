"""The accounts, what they follow and the emails that left, for the sending tests (SPEC 17b)."""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from factories import add_auth_user, add_project, add_unit_type
from sqlalchemy import text
from sqlalchemy.orm import Session

from sobreplano.application.send_alerts import SendAlerts, SendReport, SendShadowAlerts
from sobreplano.domain.alerts import (
    AlertFrequency,
    AlertPreferences,
)
from sobreplano.domain.catalog import Developer, Project
from sobreplano.domain.changes import Change, ChangeKind, HoldReason
from sobreplano.domain.consent import ALERTS, ConsentChannel, ConsentEvent, SubjectKind
from sobreplano.domain.errors import MailError
from sobreplano.domain.mail import Email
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
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday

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
    """The alerts' notice in force, and nobody yet."""
    session.execute(
        text(
            "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on)"
            " VALUES ('alerts', 1, 'active', :hashes, current_date)"
            " ON CONFLICT (code, version) DO UPDATE SET notice_hashes = excluded.notice_hashes"
        ),
        {"hashes": json.dumps({"es": HASH, "en": "b" * 64})},
    )
    return Town(session, developer)
