"""The emails about what people follow (SPEC 17b): who gets what, once, and only on working days."""

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from sobreplano.application.alert_email import alert_email, alert_links
from sobreplano.application.following import whole_catalog
from sobreplano.domain.alert_links import unsubscribe_token
from sobreplano.domain.alerts import AlertFrequency, AlertRecipient, SendKind
from sobreplano.domain.changes import Change, as_told
from sobreplano.domain.digest import Digest, FoundProject, ProjectNews, SearchNews, project_news
from sobreplano.domain.errors import MailError
from sobreplano.domain.listings import ProjectListing, PublicationStatus
from sobreplano.domain.mail import Email
from sobreplano.domain.ports import (
    AlertRecipientQuery,
    AlertSendRepository,
    CatalogChangeRepository,
    FollowRepository,
    Mailer,
    ProjectListingQuery,
    SavedSearchRepository,
)
from sobreplano.domain.search import matches_search
from sobreplano.domain.working_days import (
    IsHoliday,
    is_working_day,
    opens_the_week,
    previous_opening,
    previous_working_day,
)

BOGOTA = ZoneInfo("America/Bogota")
# The same as the schedule in infra/variables.tf; why this hour, in docs/alerts.md.
SEND_AT = time(9, 23, tzinfo=BOGOTA)


@dataclass(frozen=True)
class SendShadowAlerts:
    """Emails the owner what someone who follows every project would get, and nobody else.

    The two weeks before the alerts go live: a false one is seen here first. Both copies go: the
    daily one and, on the day that opens the week, the weekly one, which is what most people get.
    """

    changes: CatalogChangeRepository
    is_holiday: IsHoliday
    mailer: Mailer

    def __call__(self, now: datetime) -> int:
        """Send today's copies, each only if there is something in it; how many left."""
        today = now.astimezone(BOGOTA).date()
        if not is_working_day(today, self.is_holiday):
            return 0
        sent = self._send("Sombra", previous_working_day(today, self.is_holiday))
        if opens_the_week(today, self.is_holiday):
            sent += self._send("Sombra semanal", previous_opening(today, self.is_holiday))
        return sent

    def _send(self, label: str, last_sent_on: date) -> int:
        """The net changes since the sending of that day; 0 if there are none."""
        since = datetime.combine(last_sent_on, SEND_AT)
        digest = Digest(projects=project_news(_changes(self.changes, since)))
        if digest.is_empty:
            return 0
        email = alert_email(digest, None)
        self.mailer.send(Email(f"[{label}] {email.subject}", email.text, email.html))
        return 1


@dataclass(frozen=True)
class SendReport:
    """What a sending did, in totals: never who got an email."""

    sent: int = 0
    failed: int = 0


@dataclass(frozen=True)
class SendAlerts:
    """Emails each account what changed in what it follows, once a day at most.

    The claim of an email is committed before it leaves: if the process dies in between, that
    email is lost and never repeated. What changed is still in the person's account.
    """

    recipients: AlertRecipientQuery
    follows: FollowRepository
    searches: SavedSearchRepository
    changes: CatalogChangeRepository
    sends: AlertSendRepository
    listings: ProjectListingQuery
    is_holiday: IsHoliday
    mailer: Mailer
    link_key: bytes
    commit: Callable[[], None]

    def __call__(self, now: datetime) -> SendReport:
        """Send the emails of the day of now. One that fails does not stop the others."""
        today = now.astimezone(BOGOTA).date()
        if not is_working_day(today, self.is_holiday):
            return SendReport()
        weekly = opens_the_week(today, self.is_holiday)
        catalog = catalog_as_told(self.changes, self.listings)
        sent = failed = 0
        for person in self.recipients.recipients():
            if person.preferences.frequency is AlertFrequency.WEEKLY and not weekly:
                continue
            digest = self._digest(person, catalog)
            if digest.is_empty:
                continue
            if not self.sends.claim(person.user_id, SendKind.CHANGES, today.isoformat(), now):
                continue
            self.commit()
            links = alert_links(unsubscribe_token(self.link_key, person.user_id))
            try:
                self.mailer.send(alert_email(digest, links, person.email))
                sent += 1
            except MailError:
                failed += 1
        return SendReport(sent, failed)

    def _digest(self, person: AlertRecipient, catalog: Mapping[UUID, ProjectListing]) -> Digest:
        """What this account has not been told yet, of what it asked to be told."""
        covered = self.sends.covered_until(person.user_id)
        since = person.since if covered is None else max(person.since, covered)
        projects: tuple[ProjectNews, ...] = ()
        if person.preferences.projects:
            followed = self.follows.followed(person.user_id)
            projects = project_news(
                stored.change
                for stored in self.changes.available_since(since)
                if (at := stored.available_at) is not None
                and (follows_since := followed.get(stored.change.project_id)) is not None
                and at > follows_since
            )
        searches: tuple[SearchNews, ...] = ()
        if person.preferences.searches:
            searches = self._found(person.user_id, since, catalog)
        return Digest(projects, searches)

    def _found(
        self, user_id: UUID, since: datetime, catalog: Mapping[UUID, ProjectListing]
    ) -> tuple[SearchNews, ...]:
        """What each search has started to find, if it still does: a week may have passed."""
        found: dict[UUID, list[UUID]] = defaultdict(list)
        for search_id, project_id in self.searches.found_since(user_id, since):
            found[search_id].append(project_id)
        if not found:
            return ()
        news: list[SearchNews] = []
        for search in self.searches.of(user_id):
            still = [
                catalog[project_id]
                for project_id in found.get(search.id, [])
                if project_id in catalog and matches_search(catalog[project_id], search.criteria)
            ]
            if still:
                news.append(SearchNews(search.name, tuple(found_project(p) for p in still)))
        return tuple(news)


def catalog_as_told(
    changes: CatalogChangeRepository, listings: ProjectListingQuery
) -> dict[UUID, ProjectListing]:
    """The catalog with the prices already told, not with one that a single run has seen."""
    photos = changes.photos()
    return {
        project.id: as_told(project, photos[project.id])
        for project in whole_catalog(listings)
        if project.id in photos
    }


def _changes(changes: CatalogChangeRepository, since: datetime) -> list[Change]:
    return [stored.change for stored in changes.available_since(since)]


def found_project(project: ProjectListing) -> FoundProject:
    """A project as an email names it, with its lowest current price."""
    prices: Sequence[tuple[int, date]] = [
        (unit.latest_price.price_cop, unit.latest_price.observed_on)
        for unit in project.unit_types
        if unit.status is PublicationStatus.CURRENT and unit.latest_price is not None
    ]
    if not prices and project.from_price is not None and project.from_price.current:
        prices = [(project.from_price.price_cop, project.from_price.observed_on)]
    lowest = min(prices, default=None)
    return FoundProject(
        slug=project.slug,
        project=project.name,
        from_price_cop=lowest[0] if lowest else None,
        seen_on=lowest[1] if lowest else None,
    )
