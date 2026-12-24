"""POST /advisor/chat and /advisor/chat/stream: one message to the advisor, as JSON or SSE."""

import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, StringConstraints, model_validator

from sobreplano.application.consents import TurnProfile, profile_for_turn
from sobreplano.domain.advisor import AdvisorStep, TurnContext
from sobreplano.domain.errors import (
    AdvisorBudgetExceededError,
    AdvisorLimitError,
    AdvisorReservedBudgetError,
    AdvisorThreadNotFoundError,
    AdvisorTurnLimitError,
    AdvisorUnavailableError,
)
from sobreplano.domain.subsidy import CajaOption, IncomeBracket, ProfileStatus, SubsidyProfile
from sobreplano.interface.advisor_composition import today_in_bogota
from sobreplano.interface.api.auth import AdvisorCallerDep
from sobreplano.interface.api.dependencies import (
    AdvisorOpener,
    AdvisorOpenerDep,
    AskAdvisorDep,
    ConsentRepositoryDep,
    SessionDep,
)
from sobreplano.interface.api.rate_limit import AdvisorRateLimitDep

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 1000
# The stream gives up on a turn that has not ended by then and sends an `error`. The turn
# goes on in its thread and is still recorded; each model call has its own timeout too.
TURN_TIMEOUT_SECONDS = 60.0

# Status and detail of each advisor error, the same in the JSON answer and the SSE event.
ADVISOR_ERRORS: dict[type[Exception], tuple[int, str]] = {
    AdvisorThreadNotFoundError: (404, "conversation not found"),
    AdvisorTurnLimitError: (409, "conversation limit reached"),
    # Before its base class: the first match wins. An account can still ask (SPEC 17a).
    AdvisorReservedBudgetError: (503, "advisor budget without an account exhausted for today"),
    AdvisorBudgetExceededError: (503, "advisor budget exhausted for today"),
    AdvisorUnavailableError: (503, "advisor unavailable"),
    AdvisorLimitError: (503, "advisor could not answer"),
}
KNOWN_ERRORS = tuple(ADVISOR_ERRORS)
UNAVAILABLE = ADVISOR_ERRORS[AdvisorUnavailableError]

router = APIRouter(tags=["advisor"])


class ProfileIn(BaseModel):
    """The subsidy profile kept in the browser: two codes, never free text (SPEC 15b)."""

    income_bracket: IncomeBracket
    caja: CajaOption


class ChatIn(BaseModel):
    """A user message; without thread_id it starts a new conversation.

    profile comes with consent_subject, the browser's own id, or with an account: the server
    looks up that permission before the turn and uses the profile only if it is in force.
    """

    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_LENGTH)
    ]
    thread_id: UUID | None = None
    profile: ProfileIn | None = None
    consent_subject: UUID | None = None

    @model_validator(mode="after")
    def _profile_with_subject(self) -> "ChatIn":
        if self.profile is None and self.consent_subject is not None:
            raise ValueError("consent_subject goes with a profile")
        return self


class ChatOut(BaseModel):
    """The advisor's answer and the conversation to continue it in."""

    thread_id: UUID
    reply: str
    tools_used: list[str]
    projects: list[str]  # slugs of the projects the reply names, in order, at most 6
    profile_status: ProfileStatus  # used, not_sent, or consent_missing (answered without it)


class StepOut(BaseModel):
    """Data of a `step` event: one tool of the turn started or ended."""

    tool: str
    phase: Literal["start", "end"]


class StreamAnswerOut(ChatOut):
    """Data of the `answer` event, the last one of a stream that went well."""

    remaining_today: int | None  # advisor messages the client has left today; None if unlimited


class StreamErrorOut(BaseModel):
    """Data of the `error` event: the turn failed after the stream opened."""

    status: int
    detail: str


def _http_error(error: Exception) -> HTTPException:
    status, detail = _status_and_detail(error)
    return HTTPException(status_code=status, detail=detail)


def _status_and_detail(error: Exception) -> tuple[int, str]:
    for kind, answer in ADVISOR_ERRORS.items():
        if isinstance(error, kind):
            return answer
    return UNAVAILABLE


def resolve_turn_profile(
    body: ChatIn, consents: ConsentRepositoryDep, caller: AdvisorCallerDep
) -> TurnProfile:
    """The profile the turn may use, after checking the subject's permission. Writes nothing.

    A dependency, so the stream knows it before its thread starts. Neither the subject nor
    the profile is logged. 422 for a profile that nobody could have allowed.
    """
    if body.profile is not None and body.consent_subject is None and caller.account is None:
        raise HTTPException(422, detail="a profile needs consent_subject or an account")
    profile = (
        None
        if body.profile is None
        else SubsidyProfile(body.profile.income_bracket, body.profile.caja)
    )
    return profile_for_turn(consents, profile, body.consent_subject, caller.account)


TurnProfileDep = Annotated[TurnProfile, Depends(resolve_turn_profile)]


@router.post("/advisor/chat")
def chat(
    _rate_limit: AdvisorRateLimitDep,
    body: ChatIn,
    turn_profile: TurnProfileDep,
    ask: AskAdvisorDep,
    session: SessionDep,
    caller: AdvisorCallerDep,
) -> ChatOut:
    """Answer one message with Sobreplano's data.

    Commits the conversation and the token log, also before the 503 for too many tool
    rounds, so the spend is not lost.
    """
    try:
        answer = ask(
            body.thread_id,
            body.message,
            today_in_bogota().date(),
            context=TurnContext(profile=turn_profile.profile),
            budget_usd=caller.budget_usd,
        )
    except AdvisorLimitError as error:
        session.commit()
        raise _http_error(error) from error
    except KNOWN_ERRORS as error:
        raise _http_error(error) from error
    session.commit()
    return ChatOut(
        thread_id=answer.thread_id,
        reply=answer.reply.text,
        tools_used=answer.reply.tools_used,
        projects=answer.reply.projects,
        profile_status=turn_profile.status,
    )


def check_advisor_turn(
    body: ChatIn, open_advisor: AdvisorOpenerDep, caller: AdvisorCallerDep
) -> ChatIn:
    """The message, once the budget and its conversation allow an answer now.

    A dependency, so its refusals leave as HTTP codes: an HTTPException raised inside the
    stream would reach the client after the 200. Writes nothing.

    Raises:
        HTTPException: 404, 409 or 503 (budget), with the details of POST /advisor/chat.
    """
    with open_advisor() as (ask, _):
        try:
            ask.check(body.thread_id, today_in_bogota().date(), caller.budget_usd)
        except KNOWN_ERRORS as error:
            raise _http_error(error) from error
    return body


AdvisorTurnCheckDep = Annotated[ChatIn, Depends(check_advisor_turn)]


@router.post("/advisor/chat/stream", response_class=EventSourceResponse)
def chat_stream(
    advisor_pass: AdvisorRateLimitDep,
    body: AdvisorTurnCheckDep,
    turn_profile: TurnProfileDep,
    open_advisor: AdvisorOpenerDep,
    caller: AdvisorCallerDep,
) -> Iterator[ServerSentEvent]:
    """Answer one message as Server-Sent Events, telling each tool as it starts and ends.

    Events: `step` (StepOut) when a tool starts or ends, then one `answer` (StreamAnswerOut)
    or one `error` (StreamErrorOut). The answer is the verified text, never partial text.
    What is known before the turn (422, 429, 404, 409, 503) is a plain HTTP answer, as in
    POST /advisor/chat.

    The turn runs in a thread with its own session and commits the conversation and the
    token log, also after too many tool rounds. If the client goes away or the stream
    times out, the turn still ends and is recorded.
    """
    events: queue.Queue[ServerSentEvent | None] = queue.Queue()
    today = today_in_bogota().date()
    remaining_today = advisor_pass.remaining_today if advisor_pass is not None else None

    def give_back() -> None:
        # Before the event leaves: the client may ask again the moment it reads it.
        if advisor_pass is not None:
            advisor_pass.refund()

    def run() -> None:
        try:
            last = _run_turn(
                open_advisor,
                body,
                turn_profile,
                today,
                events.put,
                remaining_today,
                caller.budget_usd,
            )
            if last.event == "error":
                give_back()
            events.put(last)
        finally:
            events.put(None)  # end of the stream

    # Not a daemon: a shutdown waits for the turn, so its spend is committed.
    threading.Thread(target=run, name="advisor-turn").start()
    deadline = time.monotonic() + TURN_TIMEOUT_SECONDS
    while True:
        try:
            event = events.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            logger.error("advisor turn still running after %s s", TURN_TIMEOUT_SECONDS)
            status, detail = ADVISOR_ERRORS[AdvisorLimitError]
            give_back()
            yield _event("error", StreamErrorOut(status=status, detail=detail))
            return
        if event is None:
            return
        yield event


def _run_turn(
    open_advisor: AdvisorOpener,
    body: ChatIn,
    turn_profile: TurnProfile,
    today: date,
    put: Callable[[ServerSentEvent], None],
    remaining_today: int | None,
    budget_usd: Decimal,
) -> ServerSentEvent:
    """Run one turn, putting a `step` event per tool start and end; return the last event."""

    def on_step(step: AdvisorStep) -> None:
        put(_event("step", StepOut(tool=step.tool, phase=step.phase)))

    try:
        with open_advisor() as (ask, session):
            try:
                answer = ask(
                    body.thread_id,
                    body.message,
                    today,
                    on_step,
                    context=TurnContext(profile=turn_profile.profile),
                    budget_usd=budget_usd,
                )
            except AdvisorLimitError:
                session.commit()
                raise
            session.commit()
    except KNOWN_ERRORS as error:
        status, detail = _status_and_detail(error)
        return _event("error", StreamErrorOut(status=status, detail=detail))
    except Exception:
        # The stream is already a 200: an error event is the only way to tell the client.
        logger.exception("advisor stream turn failed")
        status, detail = UNAVAILABLE
        return _event("error", StreamErrorOut(status=status, detail=detail))
    return _event(
        "answer",
        StreamAnswerOut(
            thread_id=answer.thread_id,
            reply=answer.reply.text,
            tools_used=answer.reply.tools_used,
            projects=answer.reply.projects,
            profile_status=turn_profile.status,
            remaining_today=remaining_today,
        ),
    )


def _event(name: str, data: BaseModel) -> ServerSentEvent:
    return ServerSentEvent(event=name, data=data)
