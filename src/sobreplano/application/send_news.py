"""Sends one reviewed piece of news to who asked for its topic (SPEC 17b), after an approval."""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, time
from uuid import UUID

from sobreplano.application.alert_email import alert_links
from sobreplano.application.news_email import CapBlock, news_email
from sobreplano.application.send_alerts import BOGOTA, catalog_as_told, found_project
from sobreplano.domain.alert_links import unsubscribe_token
from sobreplano.domain.alerts import AlertRecipient, SendKind
from sobreplano.domain.catalog import Municipality, exceeds_vis_cap, vis_cap_cop
from sobreplano.domain.digest import FoundProject
from sobreplano.domain.errors import MailError, NewsError
from sobreplano.domain.listings import ProjectListing
from sobreplano.domain.mail import Email
from sobreplano.domain.news import News
from sobreplano.domain.ports import (
    AlertRecipientQuery,
    AlertSendRepository,
    CatalogChangeRepository,
    FollowRepository,
    Mailer,
    MinimumWageQuery,
    ProjectListingQuery,
)
from sobreplano.domain.regulations import MinimumWage
from sobreplano.domain.working_days import IsHoliday, is_working_day

# After the alerts of 9:23, so that they know who already got an email; the end is the one of
# Ley 2300 de 2023, earlier on a Saturday.
OPENS, CLOSES, CLOSES_ON_SATURDAY = time(10), time(19), time(15)
_SATURDAY = 5


@dataclass(frozen=True)
class NewsPlan:
    """Who a news would reach now, in totals: never who they are."""

    ready: int
    already: int  # have it from an earlier sending
    later: int  # got another email today, and the notice promises one a day at most


@dataclass(frozen=True)
class NewsReport:
    """What a sending did, in totals."""

    sent: int
    failed: int
    later: int


@dataclass(frozen=True)
class SendNews:
    """Emails a news once to each account that asked for its topic.

    As with the alerts, the claim of an email is committed before it leaves. Sending the same news
    again only reaches who does not have it.
    """

    recipients: AlertRecipientQuery
    follows: FollowRepository
    changes: CatalogChangeRepository
    sends: AlertSendRepository
    listings: ProjectListingQuery
    wages: MinimumWageQuery
    is_holiday: IsHoliday
    mailer: Mailer
    link_key: bytes
    commit: Callable[[], None]

    def plan(self, news: News, now: datetime) -> NewsPlan:
        """How many would get it if it were sent now."""
        ready, already, later = self._sorted(news, now)
        return NewsPlan(len(ready), already, later)

    def sample(self, news: News) -> Email:
        """What someone who follows every project would get, for the owner.

        Raises:
            NewsError: if the minimum wage it is about is not loaded.
        """
        wage, catalog = self._wage(news), self._priced(news)
        email = news_email(news, _block(wage, catalog, catalog), None)
        return replace(email, subject=f"[Muestra] {email.subject}")

    def __call__(self, news: News, now: datetime) -> NewsReport:
        """Send it. One email that fails does not stop the others.

        Raises:
            NewsError: outside the hours it may leave, or if the wage is not loaded.
        """
        if not may_leave(now, self.is_holiday):
            raise NewsError("news leave on working days from 10:00 to 19:00, to 15:00 on Saturday")
        wage, catalog = self._wage(news), self._priced(news)  # before any email is claimed
        ready, _, later = self._sorted(news, now)
        sent = failed = 0
        for person in ready:
            if not self.sends.claim(person.user_id, SendKind.NEWS, news.name, now):
                continue
            self.commit()
            block = _block(wage, catalog, self.follows.followed(person.user_id))
            links = alert_links(unsubscribe_token(self.link_key, person.user_id))
            try:
                self.mailer.send(news_email(news, block, links, person.email))
                sent += 1
            except MailError:
                failed += 1
        return NewsReport(sent, failed, later)

    def _sorted(self, news: News, now: datetime) -> tuple[list[AlertRecipient], int, int]:
        """Who gets it now, how many have it and how many must wait for another day."""
        today = datetime.combine(now.astimezone(BOGOTA).date(), time(0), tzinfo=BOGOTA)
        have = self.sends.claimed(SendKind.NEWS, news.name)
        emailed = self.sends.emailed_since(today)
        asked = [p for p in self.recipients.recipients() if p.preferences.wants(news.topic)]
        missing = [person for person in asked if person.user_id not in have]
        ready = [person for person in missing if person.user_id not in emailed]
        return ready, len(asked) - len(missing), len(missing) - len(ready)

    def _wage(self, news: News) -> MinimumWage | None:
        if news.wage_year is None:
            return None
        wage = self.wages.get_wage(news.wage_year)
        if wage is None:
            raise NewsError(f"the minimum wage of {news.wage_year} is not loaded yet")
        return wage

    def _priced(self, news: News) -> Mapping[UUID, tuple[ProjectListing, FoundProject]]:
        """The projects with a current price, only for the news about the wage."""
        if news.wage_year is None:
            return {}
        return {
            project_id: (listing, project)
            for project_id, listing in catalog_as_told(self.changes, self.listings).items()
            if (project := found_project(listing)).from_price_cop is not None
        }


def _block(
    wage: MinimumWage | None,
    catalog: Mapping[UUID, tuple[ProjectListing, FoundProject]],
    followed: Collection[UUID],
) -> CapBlock | None:
    if wage is None:
        return None
    under: list[FoundProject] = []
    over: list[FoundProject] = []
    for listing, project in (catalog[i] for i in followed if i in catalog):
        price = project.from_price_cop or 0
        above = exceeds_vis_cap(price, wage.amount_cop, listing.municipality)
        (over if above else under).append(project)
    return CapBlock(
        year=wage.year,
        # The cap is the same in the whole valley (VIS_CAP_SMMLV).
        cap_cop=vis_cap_cop(wage.amount_cop, Municipality.MEDELLIN),
        under=tuple(sorted(under, key=lambda p: p.project)),
        over=tuple(sorted(over, key=lambda p: p.project)),
    )


def may_leave(now: datetime, is_holiday: IsHoliday) -> bool:
    """Whether a news may be sent at that moment."""
    local = now.astimezone(BOGOTA)
    closes = CLOSES_ON_SATURDAY if local.weekday() == _SATURDAY else CLOSES
    return is_working_day(local.date(), is_holiday) and OPENS <= local.time() < closes
