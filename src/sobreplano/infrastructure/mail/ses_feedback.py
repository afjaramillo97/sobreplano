"""The bounces and complaints of the alerts, as SES publishes them in SNS (SPEC 17b)."""

from pydantic import BaseModel, Field, ValidationError

from sobreplano.domain.alerts import PauseReason


class _Address(BaseModel):
    email: str = Field(alias="emailAddress")


class _Bounce(BaseModel):
    kind: str = Field(alias="bounceType")
    recipients: list[_Address] = Field(alias="bouncedRecipients")


class _Complaint(BaseModel):
    recipients: list[_Address] = Field(alias="complainedRecipients")


class _Event(BaseModel):
    kind: str = Field(alias="eventType")
    bounce: _Bounce | None = None
    complaint: _Complaint | None = None


def paused_addresses(message: str) -> list[tuple[str, PauseReason]]:
    """Who must get no more alerts after an SES event, and why.

    A full mailbox (a transient bounce) stops nothing, and neither does any other event: SNS also
    delivers a plain text test when the topic is connected.
    """
    try:
        event = _Event.model_validate_json(message)
    except ValidationError:
        return []
    if event.kind == "Bounce" and event.bounce and event.bounce.kind == "Permanent":
        return [(address.email, PauseReason.BOUNCE) for address in event.bounce.recipients]
    if event.kind == "Complaint" and event.complaint:
        return [(address.email, PauseReason.COMPLAINT) for address in event.complaint.recipients]
    return []
