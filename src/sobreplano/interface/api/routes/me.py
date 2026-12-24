"""/me: the account of whoever signed in (SPEC 17a).

The person always comes from the token: no route takes an id. Nothing here is logged.
"""

from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from sobreplano.application.accounts import (
    AccountView,
    DeleteAccount,
    ExportAccount,
    OpenAccount,
    ReadAccount,
)
from sobreplano.domain.accounts import (
    Identity,
    PromptReason,
    SignInMethod,
    normalize_display_name,
)
from sobreplano.domain.consent import ACCOUNT, ConsentChannel, ConsentEvent, SubjectKind
from sobreplano.domain.errors import ConsentRejectedError, InvalidTokenError
from sobreplano.interface.advisor_composition import today_in_bogota
from sobreplano.interface.api.auth import TokenVerifierDep, unauthorized, verify_bearer
from sobreplano.interface.api.dependencies import (
    AccountRepositoryDep,
    ConsentRepositoryDep,
    SessionDep,
    SiteEventRepositoryDep,
)
from sobreplano.interface.api.rate_limit import AccountRateLimitDep, RateLimiterDep

router = APIRouter(tags=["account"])

Version = Annotated[int, Field(ge=1, le=1000)]
# DomainValidationError is a ValueError, so a bad name is a 422. The raw text is capped first.
DisplayName = Annotated[
    str, StringConstraints(max_length=200), AfterValidator(normalize_display_name)
]


def signed_in(
    _rate_limit: AccountRateLimitDep, request: Request, verifier: TokenVerifierDep
) -> Identity:
    """Whoever the token says, counted against the IP's limit first."""
    return verify_bearer(request, verifier)


IdentityDep = Annotated[Identity, Depends(signed_in)]


def signed_in_recently(identity: IdentityDep) -> Identity:
    """The same, for what a stolen session must not do: 403 unless they just signed in."""
    if not identity.signed_in_recently(datetime.now(UTC)):
        raise HTTPException(403, detail="recent sign-in required")
    return identity


RecentIdentityDep = Annotated[Identity, Depends(signed_in_recently)]


class PermissionOut(BaseModel):
    """A permission given or withdrawn, as recorded."""

    id: UUID
    purpose_code: str
    purpose_version: int
    policy_version: int
    granted: bool
    created_at: datetime


class MeOut(BaseModel):
    """The account as "Mi cuenta" shows it."""

    id: UUID
    display_name: str
    email: str
    sign_in_methods: list[SignInMethod]
    permissions: list[PermissionOut]  # oldest first
    created_at: datetime


class OpenAccountIn(BaseModel):
    """The last screen of the sign-up: the name and the notice accepted, as it was shown."""

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName
    reason: PromptReason
    purpose_version: Version
    notice_version: Version
    notice_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    policy_version: Version
    granted: Literal[True]  # the two checkboxes: without both there is no account
    age_confirmed: Literal[True]
    locale: Literal["es", "en"]


class RenameIn(BaseModel):
    """The new name."""

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName


class DeletedOut(BaseModel):
    """What is left after deleting: the id that finds the record of the permission."""

    id: UUID
    deleted_at: datetime


class ExportOut(BaseModel):
    """Everything Sobreplano keeps of the person."""

    exported_at: datetime
    account: dict[str, Any] | None
    identity: dict[str, Any]
    permissions: list[dict[str, Any]]
    advisor_questions: dict[date, int]  # how many a day, never what they said
    saved: dict[str, list[dict[str, Any]]]  # by table: what they follow and were sent


def _me(view: AccountView) -> MeOut:
    return MeOut(
        id=view.account.user_id,
        display_name=view.account.display_name,
        email=view.user.email,
        sign_in_methods=list(view.user.sign_in_methods),
        permissions=[
            PermissionOut.model_validate(event, from_attributes=True) for event in view.permissions
        ],
        created_at=view.account.created_at,
    )


def _read(
    identity: Identity, accounts: AccountRepositoryDep, consents: ConsentRepositoryDep
) -> MeOut:
    try:
        view = ReadAccount(accounts, consents)(identity.user_id)
    except InvalidTokenError as error:
        raise unauthorized() from error
    if view is None:
        raise HTTPException(404, detail="account not finished")
    return _me(view)


@router.get("/me")
def read_me(
    identity: IdentityDep, accounts: AccountRepositoryDep, consents: ConsentRepositoryDep
) -> MeOut:
    """The account; 404 when the person signed in but never finished the last screen."""
    return _read(identity, accounts, consents)


@router.post("/me", status_code=201, responses={200: {"model": MeOut}})
def open_me(
    identity: IdentityDep,
    body: OpenAccountIn,
    response: Response,
    accounts: AccountRepositoryDep,
    consents: ConsentRepositoryDep,
    events: SiteEventRepositoryDep,
    session: SessionDep,
) -> MeOut:
    """Create the account: 201, or 200 with the one that already existed, unchanged.

    Answers 422 when the notice is not the published one.
    """
    permission = ConsentEvent(
        subject_ref=identity.user_id,
        subject_kind=SubjectKind.USER,
        purpose_code=ACCOUNT,
        purpose_version=body.purpose_version,
        granted=body.granted,
        age_confirmed=body.age_confirmed,
        notice_version=body.notice_version,
        notice_hash=body.notice_hash,
        policy_version=body.policy_version,
        channel=ConsentChannel.WEB,
        locale=body.locale,
    )
    try:
        created = OpenAccount(accounts, consents, events)(
            identity, body.display_name, permission, body.reason, today_in_bogota().date()
        )
    except InvalidTokenError as error:
        raise unauthorized() from error
    except ConsentRejectedError as error:
        raise HTTPException(422, detail=str(error)) from error
    session.commit()
    if not created:
        response.status_code = 200
    return _read(identity, accounts, consents)


@router.patch("/me")
def rename_me(
    identity: IdentityDep,
    body: RenameIn,
    accounts: AccountRepositoryDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> MeOut:
    """Change the name; 404 without an account."""
    accounts.rename(identity.user_id, body.display_name)
    session.commit()
    return _read(identity, accounts, consents)


@router.get("/me/export")
def export_me(
    identity: RecentIdentityDep,
    accounts: AccountRepositoryDep,
    consents: ConsentRepositoryDep,
    limiter: RateLimiterDep,
) -> ExportOut:
    """Everything kept of the person, as JSON. 403 without a sign-in of the last 15 minutes."""
    try:
        data = ExportAccount(accounts, consents)(identity.user_id)
    except InvalidTokenError as error:
        raise unauthorized() from error
    return ExportOut.model_validate(
        {
            "exported_at": datetime.now(UTC),
            "account": None if data["account"] is None else vars(data["account"]),
            "identity": data["identity"],
            "permissions": [vars(event) for event in data["permissions"]],
            "advisor_questions": limiter.questions_of(identity.user_id),
            "saved": data["saved"],
        }
    )


@router.delete("/me")
def delete_me(
    identity: RecentIdentityDep,
    accounts: AccountRepositoryDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
    limiter: RateLimiterDep,
) -> DeletedOut:
    """Delete the account and its user in one transaction; only the permission's record stays.

    403 without a sign-in of the last 15 minutes.
    """
    DeleteAccount(accounts, consents)(identity.user_id)
    session.commit()
    limiter.forget_account(identity.user_id)
    return DeletedOut(id=identity.user_id, deleted_at=datetime.now(UTC))
