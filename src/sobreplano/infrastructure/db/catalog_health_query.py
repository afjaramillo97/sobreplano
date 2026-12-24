"""SQLAlchemy side of the catalog health report (SPEC 16): the entries, runs and snapshots."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.catalog_health import (
    LAUNCH_RUNS_WITHOUT_PRICE,
    CatalogEntry,
    ProjectSnapshot,
)
from sobreplano.domain.listings import ProjectFilters, ProjectSort
from sobreplano.domain.rate_limit import BOGOTA
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.db.models import (
    CatalogSnapshotRow,
    DeveloperRow,
    ProjectRow,
    ScrapeRunRow,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery

# Far above the catalog (55 projects): the report reads it whole, in one page.
_ALL = 10_000
# Enough recent runs to count the ones without a price, whatever the day of the report.
_RECENT_RUNS = LAUNCH_RUNS_WITHOUT_PRICE
_SNAPSHOT = TypeAdapter(dict[str, ProjectSnapshot])


class SqlCatalogHealthSource:
    """CatalogHealthSource over the listing query, so statuses follow the API's own rules."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def entries(self) -> list[CatalogEntry]:
        """Every housing project, in any status, with the last day it was listed."""
        days = {
            project_id: (listed_on, created_at.astimezone(BOGOTA).date())
            for project_id, listed_on, created_at in self._session.execute(
                select(ProjectRow.id, ProjectRow.last_listed_on, ProjectRow.created_at)
            )
        }
        page = SqlProjectListingQuery(self._session).list_projects(
            filters=ProjectFilters(), sort=ProjectSort.NAME, limit=_ALL, offset=0
        )
        return [CatalogEntry(item, *days[item.id]) for item in page.items]

    def run_days(self) -> dict[str, list[date]]:
        """The latest days with a succeeded run of each developer, by slug, newest first."""
        rows = self._session.execute(
            select(DeveloperRow.slug, ScrapeRunRow.run_on)
            .join(DeveloperRow, DeveloperRow.id == ScrapeRunRow.developer_id)
            .where(ScrapeRunRow.status == ScrapeRunStatus.SUCCEEDED)
            .distinct()
            .order_by(ScrapeRunRow.run_on.desc())
        )
        days: dict[str, list[date]] = defaultdict(list)
        for slug, day in rows:
            if len(days[slug]) < _RECENT_RUNS:
                days[slug].append(day)
        return dict(days)


class SqlCatalogSnapshotRepository:
    """CatalogSnapshotRepository in catalog_snapshots; writes are never committed here."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def latest_before(self, day: date) -> tuple[date, dict[str, ProjectSnapshot]] | None:
        """The newest snapshot taken before that day, with its day; None if there is none."""
        row = self._session.scalar(
            select(CatalogSnapshotRow)
            .where(CatalogSnapshotRow.taken_on < day)
            .order_by(CatalogSnapshotRow.taken_on.desc())
            .limit(1)
        )
        return None if row is None else (row.taken_on, _SNAPSHOT.validate_python(row.payload))

    def save(self, day: date, snapshot: Mapping[str, ProjectSnapshot]) -> None:
        """Insert the snapshot of a day; a repeated report replaces its own."""
        payload = {slug: asdict(project) for slug, project in snapshot.items()}
        self._session.execute(
            insert(CatalogSnapshotRow)
            .values(taken_on=day, payload=payload)
            .on_conflict_do_update(index_elements=["taken_on"], set_={"payload": payload})
        )
