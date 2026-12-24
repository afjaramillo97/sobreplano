"""SQL storage of the catalog's photos, its changes and the emails about them (SPEC 17b).

None of the repositories here commits: the sender commits a claim before the email leaves.
"""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import ColumnElement, ScalarSelect, Select, case, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session, aliased

from sobreplano.domain.alerts import Review, SendKind, StoredChange
from sobreplano.domain.changes import Change, ChangeKind, ProjectState
from sobreplano.infrastructure.db.models import (
    AlertSendRow,
    DeveloperRow,
    PriceObservationRow,
    ProjectChangeRow,
    ProjectPriceObservationRow,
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

    def _read(
        self, query: Select[ProjectChangeRow, str, str, str, date | None]
    ) -> list[StoredChange]:
        return [
            _stored(row, slug, name, developer, had_it_on)
            for row, slug, name, developer, had_it_on in self._session.execute(query)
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

    def claimed(self, kind: SendKind, reference: str) -> set[UUID]:
        """The accounts that already have that email."""
        return set(
            self._session.scalars(
                select(AlertSendRow.user_id).where(
                    AlertSendRow.kind == kind, AlertSendRow.reference == reference
                )
            )
        )

    def emailed_since(self, moment: datetime) -> set[UUID]:
        """The accounts with an email of any kind from that moment on."""
        return set(
            self._session.scalars(
                select(AlertSendRow.user_id).where(AlertSendRow.covers_until >= moment)
            )
        )


def _changes() -> Select[ProjectChangeRow, str, str, str, date | None]:
    return (
        select(ProjectChangeRow, ProjectRow.slug, ProjectRow.name, DeveloperRow.slug, _had_it_on())
        .join(ProjectRow, ProjectRow.id == ProjectChangeRow.project_id)
        .join(DeveloperRow, DeveloperRow.id == ProjectRow.developer_id)
        .order_by(ProjectChangeRow.day, ProjectRow.name, ProjectChangeRow.kind, ProjectChangeRow.id)
    )


def _had_it_on() -> ColumnElement[date | None]:
    """The last day a price change's new price was observed, before the price moved away from it.

    From the observations and not from the changes told: a price of one day counts too.
    """
    by_unit = _last_day_with_it(PriceObservationRow, "unit_type_id")
    by_project = _last_day_with_it(ProjectPriceObservationRow, "project_id")
    return case(
        (ProjectChangeRow.kind.not_in([ChangeKind.PRICE_DOWN, ChangeKind.PRICE_UP]), None),
        (ProjectChangeRow.unit_type_id.is_not(None), by_unit),
        else_=by_project,
    )


def _last_day_with_it(
    observations: type[PriceObservationRow] | type[ProjectPriceObservationRow], owner: str
) -> ScalarSelect[date]:
    """In one table of prices, whose rows belong to the change's unit type or to its project."""
    same, other = aliased(observations), aliased(observations)
    of_change = getattr(ProjectChangeRow, owner)
    moved_away = (
        select(func.max(other.observed_on))
        .where(
            getattr(other, owner) == of_change,
            other.price_cop != ProjectChangeRow.new_price_cop,
            other.observed_on < ProjectChangeRow.day,
        )
        .correlate(ProjectChangeRow)
        .scalar_subquery()
    )
    return (
        select(func.max(same.observed_on))
        .where(
            getattr(same, owner) == of_change,
            same.price_cop == ProjectChangeRow.new_price_cop,
            same.observed_on < moved_away,
        )
        .correlate(ProjectChangeRow)
        .scalar_subquery()
    )


def _stored(
    row: ProjectChangeRow, slug: str, name: str, developer: str, had_it_on: date | None
) -> StoredChange:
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
        had_it_on=had_it_on,
    )
    return StoredChange(row.id, change, row.created_at, row.review, row.reviewed_at)
