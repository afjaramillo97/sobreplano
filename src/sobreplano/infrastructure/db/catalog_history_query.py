"""SQLAlchemy side of the change detector's replay (SPEC 17b): every price ever observed."""

from collections import defaultdict
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from sobreplano.domain.catalog_history import ProjectHistory
from sobreplano.domain.listings import PricePoint, ProjectFilters, ProjectSort
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.db.models import (
    DeveloperRow,
    PriceObservationRow,
    ProjectPriceObservationRow,
    ProjectRow,
    ScrapeRunRow,
    UnitTypeRow,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery

BOGOTA = ZoneInfo("America/Bogota")
_ALL = 10_000  # far above the catalog: it is read whole


class SqlCatalogHistoryQuery:
    """Reads the whole history; it never writes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def histories(self) -> list[ProjectHistory]:
        """Every housing project, in any status, with all its prices."""
        prices: dict[UUID, list[PricePoint]] = defaultdict(list)
        for unit_id, day, price, source in self._session.execute(
            select(
                PriceObservationRow.unit_type_id,
                PriceObservationRow.observed_on,
                PriceObservationRow.price_cop,
                PriceObservationRow.source,
            ).order_by(PriceObservationRow.observed_on)
        ):
            prices[unit_id].append(PricePoint(day, price, source))
        own: dict[UUID, list[tuple[date, int]]] = defaultdict(list)
        for project_id, day, price in self._session.execute(
            select(
                ProjectPriceObservationRow.project_id,
                ProjectPriceObservationRow.observed_on,
                ProjectPriceObservationRow.price_cop,
            ).order_by(ProjectPriceObservationRow.observed_on)
        ):
            own[project_id].append((day, price))
        sold = {
            unit_id: day
            for unit_id, day in self._session.execute(select(UnitTypeRow.id, UnitTypeRow.sold_on))
            if day is not None
        }
        dates = {
            project_id: (created_at.astimezone(BOGOTA).date(), listed_on)
            for project_id, created_at, listed_on in self._session.execute(
                select(ProjectRow.id, ProjectRow.created_at, ProjectRow.last_listed_on)
            )
        }
        page = SqlProjectListingQuery(self._session).list_projects(
            filters=ProjectFilters(), sort=ProjectSort.NAME, limit=_ALL, offset=0
        )
        return [
            ProjectHistory(
                listing=listing,
                created_on=dates[listing.id][0],
                last_listed_on=dates[listing.id][1],
                unit_prices={u.id: prices[u.id] for u in listing.unit_types},
                sold_on={u.id: sold[u.id] for u in listing.unit_types if u.id in sold},
                from_prices=own[listing.id],
            )
            for listing in page.items
        ]

    def run_days(self) -> dict[str, list[date]]:
        """Every day with a succeeded run of each developer, by slug, oldest first."""
        days: dict[str, list[date]] = defaultdict(list)
        for slug, day in self._session.execute(
            select(DeveloperRow.slug, ScrapeRunRow.run_on)
            .join(DeveloperRow, DeveloperRow.id == ScrapeRunRow.developer_id)
            .where(ScrapeRunRow.status == ScrapeRunStatus.SUCCEEDED)
            .distinct()
            .order_by(ScrapeRunRow.run_on)
        ):
            days[slug].append(day)
        return dict(days)
