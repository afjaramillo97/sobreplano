"""SQL storage of the site's daily totals (table site_events_daily, SPEC 17a)."""

from datetime import date

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.events import SiteEventKind
from sobreplano.infrastructure.db.models import SiteEventsDailyRow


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
