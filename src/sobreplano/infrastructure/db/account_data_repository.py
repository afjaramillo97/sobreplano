"""SQL storage of what an account keeps: simulation, subsidy profile and answers (SPEC 17b)."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.account_data import MAX_NOTES, AdvisorNote, Saved, Simulation
from sobreplano.domain.errors import AccountLimitError
from sobreplano.domain.subsidy import SubsidyProfile
from sobreplano.infrastructure.db.follow_repository import lock_account
from sobreplano.infrastructure.db.models import (
    AccountFinancesRow,
    AccountProfileRow,
    AdvisorNoteRow,
    ProjectRow,
)


class SqlAccountDataRepository:
    """AccountDataRepository in the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, user_id: UUID) -> None:
        """Make two requests of one account wait for each other until the first one commits."""
        lock_account(self._session, user_id)

    def simulation(self, user_id: UUID) -> Saved[Simulation] | None:
        """The simulation, or None if the account keeps none."""
        row = self._session.get(AccountFinancesRow, user_id, populate_existing=True)
        return None if row is None else _simulation(row)

    def save_simulation(self, user_id: UUID, simulation: Simulation) -> Saved[Simulation]:
        """Insert it or replace the one before."""
        values = {
            "income_cop": simulation.income_cop,
            "savings_cop": simulation.savings_cop,
            "vis": simulation.vis,
            "months_to_delivery": simulation.months_to_delivery,
            "rate_ea_pct": simulation.rate_ea_pct,
            "years": simulation.years,
            "down_payment_pct": simulation.down_payment_pct,
        }
        saved_at = self._session.execute(
            insert(AccountFinancesRow)
            .values(user_id=user_id, **values)
            .on_conflict_do_update(
                index_elements=["user_id"], set_={**values, "updated_at": func.now()}
            )
            .returning(AccountFinancesRow.updated_at)
        ).scalar_one()
        return Saved(simulation, saved_at)

    def delete_simulation(self, user_id: UUID) -> None:
        """Delete it, if there was one."""
        self._session.execute(
            delete(AccountFinancesRow).where(AccountFinancesRow.user_id == user_id)
        )

    def profile(self, user_id: UUID) -> Saved[SubsidyProfile] | None:
        """The subsidy profile, or None if the account keeps none."""
        row = self._session.get(AccountProfileRow, user_id, populate_existing=True)
        if row is None:
            return None
        return Saved(SubsidyProfile(row.income_bracket, row.caja), row.updated_at)

    def save_profile(self, user_id: UUID, profile: SubsidyProfile) -> Saved[SubsidyProfile]:
        """Insert it or replace the one before."""
        values = {"income_bracket": profile.income_bracket, "caja": profile.caja}
        saved_at = self._session.execute(
            insert(AccountProfileRow)
            .values(user_id=user_id, **values)
            .on_conflict_do_update(
                index_elements=["user_id"], set_={**values, "updated_at": func.now()}
            )
            .returning(AccountProfileRow.updated_at)
        ).scalar_one()
        return Saved(profile, saved_at)

    def delete_profile(self, user_id: UUID) -> None:
        """Delete it, if there was one."""
        self._session.execute(delete(AccountProfileRow).where(AccountProfileRow.user_id == user_id))

    def notes(self, user_id: UUID) -> list[AdvisorNote]:
        """The answers an account keeps, the last one first."""
        rows = self._session.scalars(
            select(AdvisorNoteRow)
            .where(AdvisorNoteRow.user_id == user_id)
            .order_by(AdvisorNoteRow.created_at.desc(), AdvisorNoteRow.id)
        )
        return [_note(row) for row in rows]

    def add_note(self, note: AdvisorNote) -> AdvisorNote:
        """Keep an answer, naming only projects of the catalog; the same one again changes nothing.

        Raises:
            AccountLimitError: if the account already keeps MAX_NOTES.
        """
        self.lock(note.user_id)
        kept = self.notes(note.user_id)
        for other in kept:
            if (other.text, other.answered_on) == (note.text, note.answered_on):
                return other
        if len(kept) >= MAX_NOTES:
            raise AccountLimitError(f"an account keeps at most {MAX_NOTES} answers")
        known = set(
            self._session.scalars(select(ProjectRow.slug).where(ProjectRow.slug.in_(note.projects)))
        )
        row = AdvisorNoteRow(
            id=note.id,
            user_id=note.user_id,
            text=note.text,
            answered_on=note.answered_on,
            projects=[slug for slug in note.projects if slug in known],
        )
        self._session.add(row)
        self._session.flush()
        return _note(row)

    def delete_note(self, user_id: UUID, note_id: UUID) -> bool:
        """Delete an answer; False if that account keeps no such one."""
        deleted = self._session.execute(
            delete(AdvisorNoteRow)
            .where(AdvisorNoteRow.id == note_id, AdvisorNoteRow.user_id == user_id)
            .returning(AdvisorNoteRow.id)
        )
        return deleted.first() is not None


def _simulation(row: AccountFinancesRow) -> Saved[Simulation]:
    return Saved(
        Simulation(
            income_cop=row.income_cop,
            savings_cop=row.savings_cop,
            vis=row.vis,
            months_to_delivery=row.months_to_delivery,
            rate_ea_pct=row.rate_ea_pct,
            years=row.years,
            down_payment_pct=row.down_payment_pct,
        ),
        row.updated_at,
    )


def _note(row: AdvisorNoteRow) -> AdvisorNote:
    return AdvisorNote(
        id=row.id,
        user_id=row.user_id,
        text=row.text,
        answered_on=row.answered_on,
        projects=tuple(row.projects),
        created_at=row.created_at,
    )
