"""The daily detection (SPEC 17b): compare the catalog with its photo, and store what changed.

It runs after the scrapers. A developer whose run failed that day is left alone: its photo stays
and the next good run is compared with it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sobreplano.application.alert_email import held_email
from sobreplano.application.following import whole_catalog
from sobreplano.domain.alerts import Review, SavedSearch
from sobreplano.domain.changes import (
    Change,
    ChangeKind,
    ProjectState,
    as_told,
    detect_changes,
    discard,
    state_of,
)
from sobreplano.domain.listings import ProjectListing
from sobreplano.domain.ports import (
    CatalogChangeRepository,
    CatalogHealthSource,
    Mailer,
    ProjectListingQuery,
    SavedSearchRepository,
)
from sobreplano.domain.search import is_offered, matches_search


@dataclass(frozen=True)
class DetectionReport:
    """What one detection stored."""

    developers: tuple[str, ...]  # with a good run today, not photographed before
    changes: tuple[Change, ...]
    matches: int  # projects some search has started to find

    @property
    def held(self) -> tuple[Change, ...]:
        """The changes waiting for the owner."""
        return tuple(change for change in self.changes if change.held is not None)


@dataclass(frozen=True)
class DetectCatalogChanges:
    """Stores the changes of the day and the new photos, and emails the owner the held ones."""

    listings: ProjectListingQuery
    runs: CatalogHealthSource
    changes: CatalogChangeRepository
    searches: SavedSearchRepository
    mailer: Mailer

    def __call__(self, today: date) -> DetectionReport:
        """Detect the changes of today; a second call the same day finds nothing.

        Flushes only: the caller commits. The email leaves before that, so a failure of either
        repeats the whole detection. Raises whatever the ports raise (MailError included).
        """
        photos = self.changes.photos()
        ran = {slug for slug, days in self.runs.run_days().items() if today in days}
        done = {photo.developer_slug for photo in photos.values() if photo.day >= today}
        ready = ran - done
        catalog = [p for p in whole_catalog(self.listings) if p.developer_slug in ready]
        detection = detect_changes(photos, [state_of(project, today) for project in catalog])
        changes = self._forget_untold_absences(detection.changes)
        self.changes.add(changes)
        self.changes.save_photos(detection.photo)
        matches = self._match_searches(catalog, photos, detection.photo)
        report = DetectionReport(tuple(sorted(ready)), tuple(changes), matches)
        if report.held:
            self.mailer.send(held_email(report.held, today))
        return report

    def _forget_untold_absences(self, found: Sequence[Change]) -> list[Change]:
        """What was found, without the returns of projects nobody was told had left.

        Their departure is still waiting for the owner: it is discarded with the return.
        """
        waiting = {
            stored.change.project_id: stored.id
            for stored in self.changes.held()
            if stored.change.kind in (ChangeKind.SOLD_OUT, ChangeKind.WITHDRAWN)
        }
        kept: list[Change] = []
        for change in found:
            if change.kind is ChangeKind.BACK and change.project_id in waiting:
                self.changes.review(waiting[change.project_id], Review.DISCARDED)
            else:
                kept.append(change)
        return kept

    def _match_searches(
        self,
        catalog: Sequence[ProjectListing],
        before: Mapping[UUID, ProjectState],
        now: Sequence[ProjectState],
    ) -> int:
        """Record the projects each search has started to find; how many.

        Not one seen for the first time today (its price has no second run yet), nor one with a
        change waiting for the owner, nor one still told as gone. One the search already found
        when it was saved, and no longer does, is forgotten: if it returns, that is news, once.
        """
        photo = {state.project_id: state for state in now}
        waiting = {stored.change.project_id for stored in self.changes.held()}
        settled = [
            (project, as_told(project, photo[project.id]))
            for project in catalog
            if project.id in before and project.id not in waiting
        ]
        found = self.searches.matches()
        count = 0
        for search in self.searches.every():
            already = found.get(search.id, {})
            for today, told in settled:
                gone = photo[today.id].told_gone is not None
                if today.id not in already:
                    if not gone and matches_search(told, search.criteria):
                        self.searches.add_match(search.id, today.id)
                        count += 1
                elif already[today.id] and (gone or _stopped_matching(today, told, search)):
                    self.searches.forget_known(search.id, today.id)
        return count


def _stopped_matching(today: ProjectListing, told: ProjectListing, search: SavedSearch) -> bool:
    """Whether a project on offer no longer passes, by today's page and by what was told.

    Both, so that a page misread one day forgets nothing. One that only lost its prices is not on
    offer, and says nothing: neither its leaving nor its return is told (Velvet).
    """
    return is_offered(today) and not any(
        matches_search(project, search.criteria) for project in (today, told)
    )


@dataclass(frozen=True)
class ReviewHeldChanges:
    """Releases or discards the held changes of a developer and day."""

    changes: CatalogChangeRepository

    def waiting(self, developer: str | None = None, day: date | None = None) -> list[Change]:
        """The held changes without a decision, of a developer or a day if given."""
        return [
            stored.change
            for stored in self.changes.held()
            if developer in (None, stored.change.developer_slug)
            and day in (None, stored.change.day)
        ]

    def __call__(self, developer: str, day: date, review: Review) -> list[Change]:
        """Decide about them all; the released ones leave in the next email. Flushes only."""
        held = [
            stored
            for stored in self.changes.held()
            if (stored.change.developer_slug, stored.change.day) == (developer, day)
        ]
        for stored in held:
            self.changes.review(stored.id, review)
        if review is Review.DISCARDED:
            photos = self.changes.photos()
            touched: dict[UUID, ProjectState] = {}
            for stored in held:
                project = stored.change.project_id
                touched[project] = discard(touched.get(project, photos[project]), stored.change)
            self.changes.save_photos(list(touched.values()))
        return [stored.change for stored in held]
