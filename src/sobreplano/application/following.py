"""Use cases of what an account follows (SPEC 17b): searches, preferences and the permission.

None of them commits. The person always comes from a verified token or a signed link.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sobreplano.application.consents import RecordConsent
from sobreplano.domain.alerts import AlertPreferences, SavedSearch
from sobreplano.domain.consent import (
    ACCOUNT,
    ALERTS,
    ConsentChannel,
    ConsentEvent,
    SubjectKind,
    is_current,
)
from sobreplano.domain.listings import ProjectFilters, ProjectListing, ProjectSort
from sobreplano.domain.ports import (
    AlertPreferencesRepository,
    ConsentRepository,
    ProjectListingQuery,
    SavedSearchRepository,
)
from sobreplano.domain.search import SearchCriteria, matches_search

_WHOLE_CATALOG = 10_000  # far above it: about 55 projects


class AlertPermission(StrEnum):
    """What the person answered to the notice in force."""

    NONE = "none"  # never asked, or only about an earlier version
    GRANTED = "granted"
    REFUSED = "refused"


def whole_catalog(listings: ProjectListingQuery) -> list[ProjectListing]:
    """Every housing project, in any status, with all its unit types."""
    page = listings.list_projects(
        filters=ProjectFilters(), sort=ProjectSort.NAME, limit=_WHOLE_CATALOG, offset=0
    )
    return page.items


@dataclass(frozen=True)
class FoundSearch:
    """A saved search, how many projects it finds today and the newest one it has found."""

    search: SavedSearch
    matching: int
    latest: tuple[str, datetime] | None = None  # slug, and when it started to match


@dataclass(frozen=True)
class SaveSearch:
    """Saves a search with the projects it already finds: only what comes later is news."""

    searches: SavedSearchRepository
    listings: ProjectListingQuery

    def __call__(self, user_id: UUID, name: str, criteria: SearchCriteria) -> FoundSearch:
        """Save the search.

        Raises:
            DomainValidationError: if the name is not valid or the search asks for nothing.
            AccountLimitError: if the account already has the most it may keep.
        """
        search = SavedSearch(uuid4(), user_id, name, criteria.normalized())
        known = [p.id for p in whole_catalog(self.listings) if matches_search(p, search.criteria)]
        return FoundSearch(self.searches.add(search, known), len(known))


def searches_of(
    searches: SavedSearchRepository, listings: ProjectListingQuery, user_id: UUID
) -> list[FoundSearch]:
    """The searches of an account, the last one first, with what they find today."""
    saved = searches.of(user_id)
    if not saved:
        return []
    catalog: Sequence[ProjectListing] = whole_catalog(listings)
    latest = searches.latest_found(user_id)
    return [
        FoundSearch(
            search,
            sum(matches_search(project, search.criteria) for project in catalog),
            latest.get(search.id),
        )
        for search in saved
    ]


def alert_permission(consents: ConsentRepository, user_id: UUID) -> AlertPermission:
    """The person's last answer, if it is to the notice in force."""
    purpose = consents.active_purpose(ALERTS)
    latest = consents.latest(SubjectKind.USER, user_id, ALERTS)
    if purpose is None or latest is None or latest.purpose_version != purpose.version:
        return AlertPermission.NONE
    return (
        AlertPermission.GRANTED if is_current(latest, purpose.version) else AlertPermission.REFUSED
    )


@dataclass(frozen=True)
class AnswerAlertNotice:
    """Records a yes or a no to the emails."""

    consents: ConsentRepository

    def __call__(self, user_id: UUID, answer: ConsentEvent) -> None:
        """Record the answer; the same one again writes nothing.

        The age was confirmed when the account was opened, and the event copies it.

        Raises:
            ConsentRejectedError: if the answer is not to the notice in force.
            DomainValidationError: if it grants without an age confirmed in the account.
        """
        latest = self.consents.latest(SubjectKind.USER, user_id, ALERTS)
        if latest is not None and (latest.granted, latest.purpose_version) == (
            answer.granted,
            answer.purpose_version,
        ):
            return
        opened = self.consents.latest(SubjectKind.USER, user_id, ACCOUNT)
        RecordConsent(self.consents)(
            replace(answer, age_confirmed=opened is not None and opened.age_confirmed)
        )


@dataclass(frozen=True)
class ChoosePreferences:
    """Saves what the person wants to be told."""

    preferences: AlertPreferencesRepository

    def __call__(
        self, user_id: UUID, chosen: AlertPreferences, *, resume: bool, now: datetime
    ) -> AlertPreferences:
        """Save the choice. A pause made by a bounce or a complaint stays unless resume."""
        current = self.preferences.get(user_id) or AlertPreferences()
        resumed = resume and current.paused_reason is not None
        saved = replace(
            chosen,
            paused_reason=None if resumed else current.paused_reason,
            resumed_at=now if resumed else current.resumed_at,
        )
        self.preferences.save(user_id, saved)
        return saved


@dataclass(frozen=True)
class Unsubscribe:
    """Withdraws the permission from the link of an email; what is followed stays."""

    consents: ConsentRepository

    def __call__(self, user_id: UUID) -> bool:
        """Withdraw it; False, writing nothing, if there was none to withdraw.

        It repeats the version the person had accepted, which may no longer be in force.
        """
        given = self.consents.latest(SubjectKind.USER, user_id, ALERTS)
        if given is None or not given.granted:
            return False
        self.consents.add(
            replace(given, id=None, created_at=None, granted=False, channel=ConsentChannel.EMAIL)
        )
        return True
