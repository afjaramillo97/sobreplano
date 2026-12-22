"""POST /consents: record a permission given, refused or withdrawn (SPEC 15b).

Nothing here is logged: neither the subject's id nor the answer leaves the database.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from sobreplano.application.consents import RecordConsent
from sobreplano.domain.consent import ConsentChannel, ConsentEvent
from sobreplano.domain.errors import ConsentRejectedError, DomainValidationError
from sobreplano.interface.api.dependencies import ConsentRepositoryDep, SessionDep
from sobreplano.interface.api.rate_limit import ConsentRateLimitDep

router = APIRouter(tags=["consents"])

Version = Annotated[int, Field(ge=1, le=1000)]


class ConsentIn(BaseModel):
    """A permission as the browser recorded it, with the version and hash of what was shown."""

    subject_ref: UUID  # random, created by the browser at the first permission
    # An account's permission is recorded by POST /me, whose subject comes from the token: here
    # the subject is whatever the client wrote.
    purpose_code: Literal["advisor_profile"]
    purpose_version: Version
    notice_version: Version
    notice_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    policy_version: Version
    granted: bool
    age_confirmed: bool
    channel: Literal["web"]  # email withdrawals are recorded by hand, never through the API
    locale: Literal["es", "en"]


class ConsentOut(BaseModel):
    """The stored event: its id (shown in "Mi perfil") and the server's time."""

    id: UUID
    created_at: datetime


@router.post("/consents", status_code=201)
def record_consent(
    _rate_limit: ConsentRateLimitDep,
    body: ConsentIn,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> ConsentOut:
    """Record one consent event; events are never changed or deleted.

    Answers 422 when the hash is not the published notice's for that language, the purpose
    version is not the active one, or a permission is granted without the age confirmation.
    """
    try:
        event = ConsentEvent(
            subject_ref=body.subject_ref,
            purpose_code=body.purpose_code,
            purpose_version=body.purpose_version,
            granted=body.granted,
            age_confirmed=body.age_confirmed,
            notice_version=body.notice_version,
            notice_hash=body.notice_hash,
            policy_version=body.policy_version,
            channel=ConsentChannel(body.channel),
            locale=body.locale,
        )
        stored = RecordConsent(consents)(event)
    except (DomainValidationError, ConsentRejectedError) as error:
        raise HTTPException(422, detail=str(error)) from error
    session.commit()
    assert stored.id is not None and stored.created_at is not None  # noqa: S101
    return ConsentOut(id=stored.id, created_at=stored.created_at)
