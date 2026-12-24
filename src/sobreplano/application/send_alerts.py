"""The emails about what people follow (SPEC 17b): who gets what, once, and only on working days."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from sobreplano.application.alert_email import alert_email
from sobreplano.domain.changes import Change
from sobreplano.domain.digest import Digest, FoundProject, project_news
from sobreplano.domain.listings import ProjectListing, PublicationStatus
from sobreplano.domain.mail import Email
from sobreplano.domain.ports import CatalogChangeRepository, Mailer
from sobreplano.domain.working_days import IsHoliday, is_working_day, previous_working_day

BOGOTA = ZoneInfo("America/Bogota")
SEND_AT = time(8, 23, tzinfo=BOGOTA)


@dataclass(frozen=True)
class SendShadowAlerts:
    """Emails the owner what someone who follows every project would get, and nobody else.

    The two weeks before the alerts go live: a false one is seen here first.
    """

    changes: CatalogChangeRepository
    is_holiday: IsHoliday
    mailer: Mailer

    def __call__(self, now: datetime) -> int:
        """Send today's shadow email if there is anything in it; how many changes it has."""
        today = now.astimezone(BOGOTA).date()
        if not is_working_day(today, self.is_holiday):
            return 0
        since = datetime.combine(previous_working_day(today, self.is_holiday), SEND_AT)
        digest = Digest(projects=project_news(_changes(self.changes, since)))
        if digest.is_empty:
            return 0
        email = alert_email(digest, None)
        self.mailer.send(Email(f"[Sombra] {email.subject}", email.text, email.html))
        return sum(len(news.changes) for news in digest.projects)


def _changes(changes: CatalogChangeRepository, since: datetime) -> list[Change]:
    return [stored.change for stored in changes.available_since(since)]


def found_projects(
    projects: Iterable[UUID], catalog: Mapping[UUID, ProjectListing]
) -> tuple[FoundProject, ...]:
    """What the email says of the projects a search found, with their lowest current price."""
    return tuple(_found(catalog[project]) for project in projects if project in catalog)


def _found(project: ProjectListing) -> FoundProject:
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
