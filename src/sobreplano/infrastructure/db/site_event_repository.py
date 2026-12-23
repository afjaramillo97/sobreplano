"""SQL storage of the site's daily totals (table site_events_daily, SPEC 17a)."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.events import EventKind, SiteEventKind, SiteTotals
from sobreplano.infrastructure.db.models import ProjectEventsDailyRow, SiteEventsDailyRow


class SqlSiteEventRepository:
    """SiteEventRepository in the caller's session. Flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def count(self, kind: SiteEventKind, detail: str, day: date) -> None:
        """Add one to the day's total of that kind and detail.

        Raises:
            sqlalchemy.exc.IntegrityError: if the kind does not have that detail.
        """
        self._session.execute(
            insert(SiteEventsDailyRow)
            .values(day=day, kind=kind, detail=detail, count=1)
            # Row-level: two events at once both count.
            .on_conflict_do_update(
                index_elements=["day", "kind", "detail"],
                set_={"count": SiteEventsDailyRow.count + 1},
            )
        )

    def totals(self, since: date, until: date) -> SiteTotals:
        """What was counted from since to until, both included, with the views of every project."""
        views = self._session.scalar(
            select(func.coalesce(func.sum(ProjectEventsDailyRow.count), 0)).where(
                ProjectEventsDailyRow.kind == EventKind.VIEW,
                ProjectEventsDailyRow.day.between(since, until),
            )
        )
        rows = self._session.execute(
            select(
                SiteEventsDailyRow.kind,
                SiteEventsDailyRow.detail,
                func.sum(SiteEventsDailyRow.count),
            )
            .where(SiteEventsDailyRow.day.between(since, until))
            .group_by(SiteEventsDailyRow.kind, SiteEventsDailyRow.detail)
        )
        counts = {(kind, detail): int(count) for kind, detail, count in rows}
        return SiteTotals(since, until, int(views or 0), counts)
