"""SQLAlchemy side of the developers' monthly report (SPEC 16): events, listings and prices."""

from collections import defaultdict
from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Select, exists, func, literal, null, select, union_all
from sqlalchemy.orm import InstrumentedAttribute, Session

from sobreplano.domain.catalog import SaleStatus
from sobreplano.domain.developer_report import DeveloperReport, Month, PriceChange, ProjectActivity
from sobreplano.domain.events import EventKind
from sobreplano.infrastructure.db.models import (
    DeveloperRow,
    PriceObservationRow,
    ProjectEventsDailyRow,
    ProjectPriceObservationRow,
    ProjectRow,
    UnitTypeRow,
)

_BOGOTA = ZoneInfo("America/Bogota")
_Counts = dict[UUID, dict[EventKind, int]]


class SqlDeveloperReportSource:
    """DeveloperReportSource over the event totals and the append-only observations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def reports(self, month: Month) -> list[DeveloperReport]:
        """The report of every developer, by name, also of one without a single view."""
        counts, before = self._counts(month), self._counts(month.previous)
        has_previous = bool(
            self._session.scalar(select(exists().where(ProjectEventsDailyRow.day < month.start)))
        )
        projects = self._session.scalars(
            select(ProjectRow)
            .where(ProjectRow.sale_status != SaleStatus.NOT_HOUSING)
            .order_by(ProjectRow.name)
        ).all()
        prices, changes = self._observed(month), self._changes(month)
        # Midnight in Bogotá: a project created on the last evening belongs to the month.
        end = datetime.combine(month.end, time(), _BOGOTA)
        reports: list[DeveloperReport] = []
        for developer in self._session.scalars(select(DeveloperRow).order_by(DeveloperRow.name)):
            own = [project for project in projects if project.developer_id == developer.id]
            reports.append(
                DeveloperReport(
                    slug=developer.slug,
                    name=developer.name,
                    month=month,
                    projects=[
                        ProjectActivity(p.slug, p.name, counts.get(p.id, {}), before.get(p.id, {}))
                        for p in own
                        if p.id in counts or p.id in before
                    ],
                    has_previous=has_previous,
                    listed_projects=sum(
                        p.created_at < end
                        and p.last_listed_on is not None
                        and p.last_listed_on >= month.start
                        for p in own
                    ),
                    observed_prices=sum(prices.get(p.id, 0) for p in own),
                    price_changes=[change for p in own for change in changes.get(p.id, [])],
                )
            )
        return reports

    def _counts(self, month: Month) -> _Counts:
        rows = self._session.execute(
            select(
                ProjectEventsDailyRow.project_id,
                ProjectEventsDailyRow.kind,
                func.sum(ProjectEventsDailyRow.count),
            )
            .where(_within(ProjectEventsDailyRow.day, month))
            .group_by(ProjectEventsDailyRow.project_id, ProjectEventsDailyRow.kind)
        )
        counts: _Counts = defaultdict(dict)
        for project_id, kind, total in rows:
            counts[project_id][kind] = int(total)
        return dict(counts)

    def _observed(self, month: Month) -> dict[UUID, int]:
        """How many prices were observed of each project, its own "from" included."""
        observed = _observations().subquery()
        rows = self._session.execute(
            select(observed.c.project_id, func.count())
            .where(_within(observed.c.observed_on, month))
            .group_by(observed.c.project_id)
        )
        return {project_id: count for project_id, count in rows}

    def _changes(self, month: Month) -> dict[UUID, list[PriceChange]]:
        """The month's prices that differ from the one observed just before, in any month."""
        observed = _observations().subquery()
        series = select(
            observed,
            func.lag(observed.c.price_cop)
            .over(
                partition_by=(observed.c.project_id, observed.c.unit_type_id),
                order_by=(observed.c.observed_on, observed.c.observed_at),
            )
            .label("before_cop"),
        ).subquery()
        rows = self._session.execute(
            select(series)
            .where(
                _within(series.c.observed_on, month),
                series.c.before_cop.is_not(None),
                series.c.before_cop != series.c.price_cop,
            )
            .order_by(series.c.observed_on, series.c.unit_type)
        )
        changes: dict[UUID, list[PriceChange]] = defaultdict(list)
        for row in rows:
            changes[row.project_id].append(
                PriceChange(
                    row.project, row.unit_type, row.observed_on, row.before_cop, row.price_cop
                )
            )
        return dict(changes)


def _observations() -> Select[tuple[object, ...]]:
    """Every observed price: the unit types' and, with no unit type, the projects' own."""
    of_units = (
        select(
            ProjectRow.id.label("project_id"),
            ProjectRow.name.label("project"),
            UnitTypeRow.id.label("unit_type_id"),
            UnitTypeRow.name.label("unit_type"),
            PriceObservationRow.price_cop,
            PriceObservationRow.observed_on,
            PriceObservationRow.observed_at,
        )
        .join(UnitTypeRow, UnitTypeRow.id == PriceObservationRow.unit_type_id)
        .join(ProjectRow, ProjectRow.id == UnitTypeRow.project_id)
    )
    of_projects = select(
        ProjectRow.id,
        ProjectRow.name,
        null(),
        literal(None),
        ProjectPriceObservationRow.price_cop,
        ProjectPriceObservationRow.observed_on,
        ProjectPriceObservationRow.observed_at,
    ).join(ProjectRow, ProjectRow.id == ProjectPriceObservationRow.project_id)
    return select(union_all(of_units, of_projects).subquery())


def _within(
    column: ColumnElement[date] | InstrumentedAttribute[date], month: Month
) -> ColumnElement[bool]:
    return (column >= month.start) & (column < month.end)
