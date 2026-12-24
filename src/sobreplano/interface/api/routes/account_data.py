"""What an account keeps (SPEC 17b, part B): /me/finances, /me/profile, /me/notes, /me/permissions.

The person always comes from the token. Nothing here is logged, and no error names a value.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from sobreplano.application.account_data import ChangeAccountPermission, KeepInAccount
from sobreplano.domain.account_data import (
    MAX_NOTE_LENGTH,
    MAX_NOTE_PROJECTS,
    AdvisorNote,
    Saved,
    Simulation,
)
from sobreplano.domain.consent import ConsentChannel, ConsentEvent, SubjectKind
from sobreplano.domain.errors import (
    AccountLimitError,
    ConsentRejectedError,
    DomainValidationError,
    PermissionRequiredError,
)
from sobreplano.domain.subsidy import CajaOption, IncomeBracket, SubsidyProfile
from sobreplano.interface.advisor_composition import today_in_bogota
from sobreplano.interface.api.dependencies import (
    AccountDataRepositoryDep,
    ConsentRepositoryDep,
    SessionDep,
)
from sobreplano.interface.api.routes.alerts import AccountHolderDep
from sobreplano.interface.api.routes.me import PermissionOut, Version

router = APIRouter(tags=["account"])

# The permissions an account gives apart from its own; `alerts` goes with its choices.
AccountPurpose = Literal["account_sync", "advisor_profile"]
ProjectSlug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)
]
# As many digits as a JavaScript number may have.
Percentage = Annotated[Decimal, Field(max_digits=20)]


class SimulationIn(BaseModel):
    """What the calculator starts from. The domain checks the ranges."""

    model_config = ConfigDict(extra="forbid")

    income_cop: int | None
    savings_cop: int | None
    vis: bool
    months_to_delivery: int | None
    rate_ea_pct: Percentage | None  # null: the site's reference rate
    years: int
    down_payment_pct: Percentage


class SimulationOut(SimulationIn):
    """The simulation in the account and when it was saved."""

    saved_at: datetime


class SavedSimulationOut(BaseModel):
    """The simulation, or null if the account keeps none."""

    simulation: SimulationOut | None


class SubsidyProfileIn(BaseModel):
    """The subsidy profile: two codes, never free text."""

    model_config = ConfigDict(extra="forbid")

    income_bracket: IncomeBracket
    caja: CajaOption


class SubsidyProfileOut(SubsidyProfileIn):
    """The profile in the account and when it was saved."""

    saved_at: datetime


class SavedProfileOut(BaseModel):
    """The profile, or null if the account keeps none."""

    profile: SubsidyProfileOut | None


class NoteIn(BaseModel):
    """An answer of the advisor. There is no field for the question, and an extra one is a 422."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(min_length=1, max_length=MAX_NOTE_LENGTH)]
    answered_on: date
    projects: Annotated[tuple[ProjectSlug, ...], Field(max_length=MAX_NOTE_PROJECTS)] = ()


class NoteOut(BaseModel):
    """A saved answer."""

    id: UUID
    text: str
    answered_on: date
    projects: list[str]
    saved_at: datetime


class NotesOut(BaseModel):
    """The saved answers, the last one first."""

    notes: list[NoteOut]


class GivePermissionIn(BaseModel):
    """A yes to a notice, as it was shown. "Ahora no" sends nothing."""

    model_config = ConfigDict(extra="forbid")

    purpose_version: Version
    notice_version: Version
    notice_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    policy_version: Version
    granted: Literal[True]
    locale: Literal["es", "en"]


# Simulation


@router.get("/me/finances")
def read_simulation(
    user_id: AccountHolderDep, data: AccountDataRepositoryDep
) -> SavedSimulationOut:
    """The simulation the account keeps."""
    saved = data.simulation(user_id)
    return SavedSimulationOut(simulation=None if saved is None else _simulation(saved))


@router.put("/me/finances")
def save_simulation(
    user_id: AccountHolderDep,
    body: SimulationIn,
    data: AccountDataRepositoryDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> SimulationOut:
    """Save the simulation over the one before. 403 without the `account_sync` permission."""
    try:
        saved = KeepInAccount(data, consents).simulation(user_id, Simulation(**body.model_dump()))
    except DomainValidationError as error:
        raise HTTPException(422, detail=str(error)) from error
    except PermissionRequiredError as error:
        raise HTTPException(403, detail=str(error)) from error
    session.commit()
    return _simulation(saved)


@router.delete("/me/finances", status_code=204)
def delete_simulation(
    user_id: AccountHolderDep, data: AccountDataRepositoryDep, session: SessionDep
) -> None:
    """Delete the account's simulation; the same answer if there was none."""
    data.delete_simulation(user_id)
    session.commit()


# Subsidy profile


@router.get("/me/profile")
def read_profile(user_id: AccountHolderDep, data: AccountDataRepositoryDep) -> SavedProfileOut:
    """The subsidy profile the account keeps."""
    saved = data.profile(user_id)
    return SavedProfileOut(profile=None if saved is None else _profile(saved))


@router.put("/me/profile")
def save_profile(
    user_id: AccountHolderDep,
    body: SubsidyProfileIn,
    data: AccountDataRepositoryDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> SubsidyProfileOut:
    """Save the profile over the one before. 403 without the `account_sync` permission.

    It does not let the advisor use it: that is `advisor_profile`, and it travels in each turn.
    """
    profile = SubsidyProfile(body.income_bracket, body.caja)
    try:
        saved = KeepInAccount(data, consents).profile(user_id, profile)
    except PermissionRequiredError as error:
        raise HTTPException(403, detail=str(error)) from error
    session.commit()
    return _profile(saved)


@router.delete("/me/profile", status_code=204)
def delete_profile(
    user_id: AccountHolderDep, data: AccountDataRepositoryDep, session: SessionDep
) -> None:
    """Delete the account's profile; the same answer if there was none."""
    data.delete_profile(user_id)
    session.commit()


# Answers of the advisor


@router.get("/me/notes")
def read_notes(user_id: AccountHolderDep, data: AccountDataRepositoryDep) -> NotesOut:
    """The answers the account keeps."""
    return NotesOut(notes=[_note(note) for note in data.notes(user_id)])


@router.post("/me/notes", status_code=201)
def save_note(
    user_id: AccountHolderDep, body: NoteIn, data: AccountDataRepositoryDep, session: SessionDep
) -> NoteOut:
    """Keep an answer; the same one twice is kept once. 409: the account keeps too many.

    A slug that is not in the catalog is left out.
    """
    if body.answered_on > today_in_bogota().date():
        raise HTTPException(422, detail="answered_on is in the future")
    try:
        note = data.add_note(
            AdvisorNote(uuid4(), user_id, body.text, body.answered_on, body.projects)
        )
    except DomainValidationError as error:
        raise HTTPException(422, detail=str(error)) from error
    except AccountLimitError as error:
        raise HTTPException(409, detail=str(error)) from error
    session.commit()
    return _note(note)


@router.delete("/me/notes/{note_id}", status_code=204)
def delete_note(
    user_id: AccountHolderDep, note_id: UUID, data: AccountDataRepositoryDep, session: SessionDep
) -> None:
    """Delete an answer; 404 if the account keeps no such one."""
    if not data.delete_note(user_id, note_id):
        raise HTTPException(404, detail="note not found")
    session.commit()


# Permissions


@router.put("/me/permissions/{purpose}")
def give_permission(
    user_id: AccountHolderDep,
    purpose: AccountPurpose,
    body: GivePermissionIn,
    data: AccountDataRepositoryDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> PermissionOut:
    """Record the yes to a notice, on every device of the account. Saves no data by itself.

    422 when the notice is not the published one.
    """
    answer = ConsentEvent(
        subject_ref=user_id,
        subject_kind=SubjectKind.USER,
        purpose_code=purpose,
        purpose_version=body.purpose_version,
        granted=body.granted,
        # The use case copies the real one from the account.
        age_confirmed=True,
        notice_version=body.notice_version,
        notice_hash=body.notice_hash,
        policy_version=body.policy_version,
        channel=ConsentChannel.WEB,
        locale=body.locale,
    )
    try:
        given = ChangeAccountPermission(data, consents).give(user_id, answer)
    except (ConsentRejectedError, DomainValidationError) as error:
        raise HTTPException(422, detail=str(error)) from error
    session.commit()
    return PermissionOut.model_validate(given, from_attributes=True)


@router.delete("/me/permissions/{purpose}", status_code=204)
def withdraw_permission(
    user_id: AccountHolderDep,
    purpose: AccountPurpose,
    data: AccountDataRepositoryDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> None:
    """Withdraw a permission; the same answer if it was not given.

    Without `account_sync` the simulation and the profile are deleted at once; the answers stay.
    """
    ChangeAccountPermission(data, consents).withdraw(user_id, purpose)
    session.commit()


def _simulation(saved: Saved[Simulation]) -> SimulationOut:
    return SimulationOut(**vars(saved.value), saved_at=saved.saved_at)


def _profile(saved: Saved[SubsidyProfile]) -> SubsidyProfileOut:
    return SubsidyProfileOut(
        income_bracket=saved.value.income_bracket, caja=saved.value.caja, saved_at=saved.saved_at
    )


def _note(note: AdvisorNote) -> NoteOut:
    assert note.created_at is not None  # noqa: S101 (set by the database)
    return NoteOut(
        id=note.id,
        text=note.text,
        answered_on=note.answered_on,
        projects=list(note.projects),
        saved_at=note.created_at,
    )
