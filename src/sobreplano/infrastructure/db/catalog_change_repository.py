"""SQL storage of the catalog's photos, its changes and the emails about them (SPEC 17b).

None of the repositories here commits: the sender commits a claim before the email leaves.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from sobreplano.domain.alerts import Review, SendKind, StoredChange
from sobreplano.domain.changes import Change, ProjectState
from sobreplano.infrastructure.db.models import (
    AlertSendRow,
    DeveloperRow,
    ProjectChangeRow,
    ProjectRow,
    ProjectStateRow,
)

_STATE = TypeAdapter(ProjectState)


class SqlCatalogChangeRepository:
    """CatalogChangeRepository in the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def photos(self) -> dict[UUID, ProjectState]:
        """The last photo of every project."""
        rows = self._session.scalars(select(ProjectStateRow))
        return {row.project_id: _STATE.validate_python(row.payload) for row in rows}

    def save_photos(self, states: Sequence[ProjectState]) -> None:
        """Replace the photo of each of these projects."""
        for state in states:
            payload = _STATE.dump_python(state, mode="json")
            self._session.execute(
                insert(ProjectStateRow)
                .values(project_id=state.project_id, day=state.day, payload=payload)
                .on_conflict_do_update(
                    index_elements=["project_id"],
                    set_={"day": state.day, "payload": payload, "updated_at": func.now()},
                )
            )

    def add(self, changes: Sequence[Change]) -> None:
        """Insert the changes of a run.

        Raises:
            sqlalchemy.exc.IntegrityError: if one was already stored that day.
        """
        if not changes:
            return
        self._session.execute(
            insert(ProjectChangeRow),
            [
                {
                    "id": uuid4(),
                    "project_id": change.project_id,
                    "day": change.day,
                    "kind": change.kind,
                    "unit_type_id": change.unit_id,
                    "unit_name": change.unit,
                    "area_m2": change.area_m2,
                    "old_price_cop": change.old_price_cop,
                    "new_price_cop": change.new_price_cop,
                    "held": change.held,
                }
                for change in changes
            ],
        )

    def held(self) -> list[StoredChange]:
        """The held changes the owner has not decided about, oldest first."""
        return self._read(
            _changes().where(ProjectChangeRow.held.is_not(None), ProjectChangeRow.review.is_(None))
        )

    def review(self, change_id: UUID, review: Review) -> None:
        """Write the owner's decision about a held change.

        Raises:
            sqlalchemy.exc.DBAPIError: if it was not held or was already decided (the trigger).
        """
        self._session.execute(
            update(ProjectChangeRow)
            .where(ProjectChangeRow.id == change_id)
            .values(review=review, reviewed_at=func.now())
        )

    def available_since(self, since: datetime) -> list[StoredChange]:
        """The changes that may be sent since a moment: found, or released, after it."""
        return self._read(
            _changes().where(
                or_(
                    ProjectChangeRow.held.is_(None) & (ProjectChangeRow.created_at > since),
                    (ProjectChangeRow.review == Review.RELEASED)
                    & (ProjectChangeRow.reviewed_at > since),
                )
            )
        )

    def latest(self, project_ids: Sequence[UUID]) -> dict[UUID, StoredChange]:
        """The last change of each project that was not held back."""
        shown = or_(ProjectChangeRow.held.is_(None), ProjectChangeRow.review == Review.RELEASED)
        newest = (
            select(ProjectChangeRow.id)
            .ext(distinct_on(ProjectChangeRow.project_id))
            .where(ProjectChangeRow.project_id.in_(project_ids), shown)
            .order_by(
                ProjectChangeRow.project_id,
                ProjectChangeRow.day.desc(),
                ProjectChangeRow.created_at.desc(),
                ProjectChangeRow.id,
            )
        )
        found = self._read(_changes().where(ProjectChangeRow.id.in_(newest)))
        return {stored.change.project_id: stored for stored in found}

    def _read(self, query: Select[ProjectChangeRow, str, str, str]) -> list[StoredChange]:
        return [
            _stored(row, slug, name, developer)
            for row, slug, name, developer in self._session.execute(query)
        ]


class SqlAlertSendRepository:
    """AlertSendRepository in the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def claim(self, user_id: UUID, kind: SendKind, reference: str, covers_until: datetime) -> bool:
        """Take the right to send one email; False if someone already took it."""
        claimed = self._session.execute(
            insert(AlertSendRow)
            .values(
                id=uuid4(),
                user_id=user_id,
                kind=kind,
                reference=reference,
                covers_until=covers_until,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "kind", "reference"])
            .returning(AlertSendRow.id)
        )
        return claimed.first() is not None

    def covered_until(self, user_id: UUID) -> datetime | None:
        """The moment the last email of changes reached, or None if there was none."""
        return self._session.scalar(
            select(func.max(AlertSendRow.covers_until)).where(
                AlertSendRow.user_id == user_id, AlertSendRow.kind == SendKind.CHANGES
            )
        )


def _changes() -> Select[ProjectChangeRow, str, str, str]:
    return (
        select(ProjectChangeRow, ProjectRow.slug, ProjectRow.name, DeveloperRow.slug)
        .join(ProjectRow, ProjectRow.id == ProjectChangeRow.project_id)
        .join(DeveloperRow, DeveloperRow.id == ProjectRow.developer_id)
        .order_by(ProjectChangeRow.day, ProjectRow.name, ProjectChangeRow.kind, ProjectChangeRow.id)
    )


def _stored(row: ProjectChangeRow, slug: str, name: str, developer: str) -> StoredChange:
    change = Change(
        project_id=row.project_id,
        slug=slug,
        project=name,
        developer_slug=developer,
        day=row.day,
        kind=row.kind,
        unit_id=row.unit_type_id,
        unit=row.unit_name,
        area_m2=row.area_m2,
        old_price_cop=row.old_price_cop,
        new_price_cop=row.new_price_cop,
        held=row.held,
    )
    return StoredChange(row.id, change, row.created_at, row.review, row.reviewed_at)
