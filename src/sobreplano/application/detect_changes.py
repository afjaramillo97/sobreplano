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
from sobreplano.domain.alerts import Review
from sobreplano.domain.changes import (
    Change,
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
from sobreplano.domain.search import matches_search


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
        self.changes.add(detection.changes)
        self.changes.save_photos(detection.photo)
        matches = self._match_searches(catalog, photos, detection.photo)
        report = DetectionReport(tuple(sorted(ready)), tuple(detection.changes), matches)
        if report.held:
            self.mailer.send(held_email(report.held, today))
        return report

    def _match_searches(
        self,
        catalog: Sequence[ProjectListing],
        before: Mapping[UUID, ProjectState],
        now: Sequence[ProjectState],
    ) -> int:
        """Record the projects each search has started to find.

        Not one seen for the first time today (its price has no second run yet), nor one with a
        change waiting for the owner, nor one still told as gone.
        """
        photo = {state.project_id: state for state in now}
        waiting = {stored.change.project_id for stored in self.changes.held()}
        settled = [
            as_told(project, photo[project.id])
            for project in catalog
            if project.id in before
            and project.id not in waiting
            and photo[project.id].told_gone is None
        ]
        found = self.searches.matches()
        count = 0
        for search in self.searches.every():
            already = found.get(search.id, set())
            for project in settled:
                if project.id not in already and matches_search(project, search.criteria):
                    self.searches.add_match(search.id, project.id)
                    count += 1
        return count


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
