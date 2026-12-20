"""Advisor value types: one LLM call's usage, a turn's context and the reply to a message."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.subsidy import SubsidyProfile


@dataclass(frozen=True)
class LlmCall:
    """Model and tokens of one LLM call (constitution, principle 5).

    Raises:
        DomainValidationError: if a token count is negative.
    """

    model: str  # "provider:model" as configured, not the name the API echoes back
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal | None  # None when the model is not in the price table
    prompt_version: str | None  # version of the system prompt the call was sent with

    def __post_init__(self) -> None:
        if self.input_tokens < 0 or self.output_tokens < 0:
            raise DomainValidationError("token counts must be >= 0")


@dataclass(frozen=True)
class ToolCallRecord:
    """One tool call of a turn: what the model asked for and what the tool returned."""

    name: str
    args: dict[str, object]
    output: str  # the ToolMessage content (compact JSON, or the error text)


@dataclass(frozen=True)
class AdvisorStep:
    """One tool of a turn starting or ending, for the live progress of the web."""

    tool: str  # name of the tool, as in tools_used
    phase: Literal["start", "end"]


@dataclass(frozen=True)
class TurnContext:
    """What one turn knows besides the thread: never stored in the conversation (SPEC 15b).

    profile is the subsidy profile, only when the person's permission is in force.
    """

    profile: SubsidyProfile | None = None


@dataclass(frozen=True)
class AdvisorReply:
    """The advisor's answer to one message, with the tools and LLM calls it took."""

    text: str
    tools_used: list[str]  # in call order, repeats included
    llm_calls: list[LlmCall]
    tool_calls: list[ToolCallRecord]  # in call order, with their arguments and results
    # Guardrails that fired, e.g. "input_redacted:email"; empty on a plain turn.
    guardrails: list[str] = field(default_factory=list[str])
    # Slugs of the projects the answer names, in order of first mention.
    projects: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class AdvisorAnswer:
    """A reply together with the conversation it belongs to."""

    thread_id: UUID
    reply: AdvisorReply
