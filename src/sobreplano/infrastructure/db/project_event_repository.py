"""SQL storage of the daily totals of views and clicks (table project_events_daily, SPEC 16)."""

from datetime import date

from sqlalchemy import literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.events import EventKind
from sobreplano.infrastructure.db.models import ProjectEventsDailyRow, ProjectRow


class SqlProjectEventRepository:
    """ProjectEventRepository in the caller's session. Flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def count(self, slug: str, kind: EventKind, day: date) -> bool:
        """Add one to the project's total of that kind and day; False, with no row, without it."""
        columns = ProjectEventsDailyRow.__table__.c
        project = select(
            ProjectRow.id, literal(day), literal(kind, columns.kind.type), literal(1)
        ).where(ProjectRow.slug == slug)
        statement = (
            insert(ProjectEventsDailyRow)
            .from_select(["project_id", "day", "kind", "count"], project)
            # Row-level: two clicks at once both count.
            .on_conflict_do_update(
                index_elements=["project_id", "day", "kind"],
                set_={"count": ProjectEventsDailyRow.count + 1},
            )
            .returning(ProjectEventsDailyRow.count)
        )
        return self._session.execute(statement).first() is not None
