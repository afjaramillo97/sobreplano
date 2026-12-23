"""LangGraph implementation of the AdvisorAgent port."""

import logging
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphRecursionError

# No stubs in langgraph.graph; see graph.py.
from langgraph.graph import MessagesState  # pyright: ignore[reportMissingTypeStubs]
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]
from openai import APIError

from sobreplano.domain.advisor import AdvisorReply, AdvisorStep, ToolCallRecord, TurnContext
from sobreplano.domain.errors import AdvisorLimitError, AdvisorUnavailableError
from sobreplano.domain.figures import (
    all_numbers,
    ungrounded_citations,
    ungrounded_figures,
    ungrounded_links,
    ungrounded_smmlv,
)
from sobreplano.domain.language import Language, detect_language
from sobreplano.domain.privacy import redact_personal_data, redact_sensitive_mentions
from sobreplano.domain.subsidy import profile_context, scrub_profile_codes
from sobreplano.infrastructure.advisor.graph import (
    MAX_QUESTIONS_IN_CONTEXT,
    RECURSION_LIMIT,
    SYSTEM_PROMPT,
    build_advisor_graph,
    recent_messages,
    with_question,
)
from sobreplano.infrastructure.advisor.grounding import (
    SMMLV_ECHO_TOOLS,
    thread_source_numbers,
    thread_source_texts,
    tool_definition_numbers,
)
from sobreplano.infrastructure.advisor.mentions import mentioned_projects
from sobreplano.infrastructure.advisor.step_callback import StepCallback
from sobreplano.infrastructure.advisor.tools import DETAIL_LIMIT_RESULT
from sobreplano.infrastructure.advisor.usage_callback import UsageCallback

logger = logging.getLogger(__name__)

FIGURE_PROBLEM = "ungrounded_figure"
SENSITIVE_EVENT = "sensitive_redacted"  # the thread keeps "[dato sensible]" (SPEC 15b)
ORPHAN_TOOL_RESULT = '{"error": "tool round limit reached"}'
REWRITE_NOTE = (
    "Rewrite the answer using only figures, norms and links from tool results, or say you "
    "do not have them. Without a source in this conversation: {problems}."
)
# The answer when the rewrite still has figures with no source, in the user's language.
UNVERIFIED_ANSWER: dict[Language, str] = {
    "es": (
        "No pude verificar algunas cifras de mi respuesta; ¿puedes reformular la pregunta "
        "o pedirme un proyecto en particular?"
    ),
    "en": (
        "I could not verify some figures in my answer; could you rephrase the question "
        "or ask me about a specific project?"
    ),
}


class LangGraphAdvisor:
    """Answers a message by running the advisor graph on the conversation's checkpoint."""

    def __init__(
        self,
        chat_model: Callable[[], BaseChatModel],
        model_name: str,
        tools: Callable[[], Sequence[BaseTool]],
        checkpointer: BaseCheckpointSaver[Any],
        callbacks: Sequence[BaseCallbackHandler] = (),
        tags: Sequence[str] = (),
        extra_context: str = "",
    ) -> None:
        # A factory, so a missing API key fails on the first message and not before the
        # use case has checked the budget.
        self._chat_model = chat_model
        self._model_name = model_name
        self._tools = tools
        # A factory: each message gets fresh tools, so their per-message detail limit starts
        # at zero whoever calls the advisor (API, terminal or evals).
        # Defaults and limits the model is told about, such as the 30 % down payment.
        self._known_numbers = tool_definition_numbers(tools())
        self._checkpointer = checkpointer
        # Tracing (Langfuse): extra callbacks, and tags that say where the turn came from.
        self._callbacks = list(callbacks)
        self._tags = list(tags)
        # Evals only: text that follows the system prompt (see build_advisor_graph).
        self._extra_context = extra_context

    def reply(
        self,
        thread_id: UUID,
        message: str,
        on_step: Callable[[AdvisorStep], None] | None = None,
        context: TurnContext | None = None,
    ) -> AdvisorReply:
        """Run one turn of the conversation and return the last answer.

        Personal data in message is redacted before the graph runs, so the model, the memory
        and Langfuse only ever see the redacted text; the answer is redacted too, in the
        reply and in the thread. A sentence telling sensitive data about the user reaches the
        model, which needs it to answer, but the thread keeps "[dato sensible]" instead.

        context.profile, if any, is a system message of this turn only: never in the thread.
        Its figures count as sources for the check below, and the rewrite reads it too. The
        thread keeps no bracket or caja code: tool calls and results that name one are stored
        with "[perfil de subsidio]" instead.

        Every figure of the answer must come from the thread (user messages, tool results
        and arguments) or the tool definitions. If one does not, the model rewrites the
        answer once without tools; if the rewrite still has one, the answer is a fixed text.
        Either way the thread keeps a single final answer.

        on_step, if given, hears each tool start and end through a LangChain callback; the
        graph and the answer are the same with or without it. The reply's projects are
        the ones the final text names, after redaction and the figure check.

        Raises:
            AdvisorUnavailableError: if there is no API key or the provider fails.
            AdvisorLimitError: if the turn needs more than MAX_TOOL_ROUNDS tool rounds;
                it carries the LLM calls made so they can be recorded.
        """
        redacted = redact_personal_data(message)
        guardrails = _events("input_redacted", redacted.kinds)
        sensitive = redact_sensitive_mentions(redacted.text)
        if sensitive.kinds:
            guardrails.append(SENSITIVE_EVENT)
        # The thread is written at every step, so it gets the redacted question from the start: a
        # turn that fails or is cut has nothing to undo. Only the model reads the sentence.
        question = HumanMessage(redacted.text, id=str(uuid4()))
        stored = HumanMessage(sensitive.text if sensitive.kinds else redacted.text, id=question.id)
        profile = context.profile if context is not None else None
        turn_context = profile_context(profile) if profile is not None else ""
        chat_model = self._chat_model()
        tools = self._tools()
        graph = build_advisor_graph(
            chat_model, tools, self._checkpointer, self._extra_context, turn_context, question
        )
        usage = UsageCallback(self._model_name, SYSTEM_PROMPT.version)
        steps = [StepCallback(on_step)] if on_step is not None else []
        config: RunnableConfig = {
            "configurable": {"thread_id": str(thread_id)},
            "recursion_limit": RECURSION_LIMIT,
            "callbacks": [usage, *steps, *self._callbacks],
            # Read by the Langfuse handler: the conversation is the session.
            "metadata": {
                "langfuse_session_id": str(thread_id),
                "langfuse_tags": [*self._tags, *guardrails],
                "prompt_version": SYSTEM_PROMPT.version,
                "model": self._model_name,
            },
        }
        before = len(graph.get_state(config).values.get("messages", []))
        try:
            # Partly unknown overloads in langgraph's invoke (see graph.py).
            result = graph.invoke(  # pyright: ignore[reportUnknownMemberType]
                {"messages": [stored]}, config
            )
        except GraphRecursionError as error:
            _close_orphan_tool_calls(graph, config)
            self._scrub_failed_turn(graph, config, thread_id, before)
            raise AdvisorLimitError("too many tool rounds", usage.calls) from error
        except Exception as error:
            self._scrub_failed_turn(graph, config, thread_id, before)
            if isinstance(error, APIError):
                raise AdvisorUnavailableError(f"provider error: {type(error).__name__}") from error
            raise

        new_messages = result["messages"][before:]
        tools_used = [
            call["name"]
            for message in new_messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        ]
        outputs = {
            message.tool_call_id: message.text
            for message in new_messages
            if isinstance(message, ToolMessage)
        }
        tool_calls = [
            ToolCallRecord(
                name=call["name"],
                args=dict(call["args"]),
                output=outputs.get(call["id"] or "", ""),
            )
            for message in new_messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        ]
        answer = new_messages[-1]
        # Redact before checking figures, so a phone number is never read as an amount.
        output = redact_personal_data(answer.text if isinstance(answer, AIMessage) else "")
        text, kinds = output.text, output.kinds
        replacements: list[AnyMessage] = []
        if isinstance(answer, AIMessage):
            messages = with_question(result["messages"], question)
            text, events = self._grounded_text(
                chat_model, tools, config, messages, text, turn_context
            )
            rewrite = redact_personal_data(text)  # the rewrite may rebuild personal data
            text, kinds = rewrite.text, [*kinds, *rewrite.kinds]
            guardrails += events
            if text != answer.text:
                # A rewritten or redacted answer replaces the original in the thread too.
                replacements.append(AIMessage(content=text, id=answer.id))
        # The thread never keeps a bracket or caja code: not in a tool call, nor in its result.
        replacements += _scrubbed_tool_messages(new_messages)
        if replacements:
            self._rewrite_thread(graph, config, thread_id, replacements)
        guardrails += _events("output_redacted", kinds)
        if any(call.output == DETAIL_LIMIT_RESULT for call in tool_calls):
            guardrails.append("detail_limit")
        return AdvisorReply(
            text=text,
            tools_used=tools_used,
            llm_calls=usage.calls,
            tool_calls=tool_calls,
            guardrails=guardrails,
            projects=mentioned_projects(text, tool_calls),
        )

    def _scrub_failed_turn(
        self,
        graph: CompiledStateGraph[MessagesState, None, MessagesState, MessagesState],
        config: RunnableConfig,
        thread_id: UUID,
        before: int,
    ) -> None:
        """Take the profile codes out of the tool calls a failed turn left in the thread.

        Never raises: the turn's own error is the one to report.
        """
        try:
            messages = graph.get_state(config).values.get("messages", [])
            if replacements := _scrubbed_tool_messages(messages[before:]):
                self._rewrite_thread(graph, config, thread_id, replacements)
        except Exception as error:
            # Only the type: the message of a database error may quote what was being written.
            logger.error("advisor thread not scrubbed: %s", type(error).__name__)

    def _rewrite_thread(
        self,
        graph: CompiledStateGraph[MessagesState, None, MessagesState, MessagesState],
        config: RunnableConfig,
        thread_id: UUID,
        replacements: Sequence[AnyMessage],
    ) -> None:
        """Keep only the cleaned thread: the earlier checkpoints of the turn go.

        The checkpointer keeps a checkpoint and pending writes per step, so a message replaced
        in the last one is still whole in the others. The thread is deleted and written again,
        once, with the cleaned messages (SPEC 15b: a profile code or a rewritten answer is
        stored nowhere; a sensitive sentence never gets there).
        """
        by_id: dict[str | None, AnyMessage] = {message.id: message for message in replacements}
        current: list[AnyMessage] = graph.get_state(config).values["messages"]
        messages = [by_id.get(message.id) or message for message in current]
        self._checkpointer.delete_thread(str(thread_id))
        _replace_messages(graph, config, messages)

    def _grounded_text(
        self,
        chat_model: BaseChatModel,
        tools: Sequence[BaseTool],
        config: RunnableConfig,
        messages: Sequence[AnyMessage],
        text: str,
        turn_context: str = "",
    ) -> tuple[str, list[str]]:
        """The answer if all its figures have a source, else one rewrite, else a fixed text.

        turn_context (the profile) is a source of figures and goes to the rewrite. Returns
        the text to keep and the guardrail events that fired.
        """
        check = _Grounding(messages, self._known_numbers, turn_context)
        problems = check.problems(text)
        if not problems:
            return text, []
        note = REWRITE_NOTE.format(problems="; ".join(problems.values()))
        # Figures keep their SPEC 10 events (the retry ones); the SPEC 15a kinds add their own.
        events = [kind for kind in problems if kind != FIGURE_PROBLEM]
        context = recent_messages(messages, MAX_QUESTIONS_IN_CONTEXT)
        # Tools stay declared, because some providers reject a history with tool calls and
        # no tools, but tool_choice="none" forbids calling them: the rewrite can only use
        # what the thread already has. The config's UsageCallback records the call.
        model = chat_model.bind_tools(tools, tool_choice="none")
        system = [SystemMessage(SYSTEM_PROMPT.text)]
        if turn_context:
            system.append(SystemMessage(turn_context))
        try:
            rewrite = model.invoke([*system, *context, SystemMessage(note)], config)
        except APIError:
            # The answer was already there; a failed rewrite is not a failed turn.
            return _unverified(messages), [*events, "ungrounded_retry", "ungrounded_fallback"]
        rewritten = rewrite.text
        if rewritten.strip() and not check.problems(rewritten):
            return rewritten, [*events, "ungrounded_retry"]
        return _unverified(messages), [*events, "ungrounded_retry", "ungrounded_fallback"]


class _Grounding:
    """What an answer may quote: figures, SMMLV amounts, citations and links with a source."""

    def __init__(
        self,
        messages: Sequence[AnyMessage],
        known_numbers: Sequence[Decimal],
        turn_context: str = "",
    ) -> None:
        # The profile the person authorized is what they told us, like a user message.
        extra = [turn_context] if turn_context else []
        extra_numbers = [n for text in extra for n in all_numbers(text)]
        self._numbers = [*thread_source_numbers(messages), *known_numbers, *extra_numbers]
        self._texts = [*thread_source_texts(messages), *extra]
        smmlv_texts = thread_source_texts(messages, exclude_tools=SMMLV_ECHO_TOOLS)
        self._smmlv_numbers = [n for text in [*smmlv_texts, *extra] for n in all_numbers(text)]

    def problems(self, text: str) -> dict[str, str]:
        """Event name -> what is wrong, for each kind of item without a source; empty if none."""
        found: dict[str, str] = {}
        if figures := ungrounded_figures(text, self._numbers):
            found[FIGURE_PROBLEM] = "figures " + ", ".join(f.raw for f in figures)
        if amounts := ungrounded_smmlv(text, self._smmlv_numbers):
            found["ungrounded_smmlv"] = "SMMLV amounts " + ", ".join(a.raw for a in amounts)
        if citations := ungrounded_citations(text, self._texts):
            found["ungrounded_citation"] = "norms " + ", ".join(c.raw for c in citations)
        if links := ungrounded_links(text, self._texts):
            found["ungrounded_link"] = "links " + ", ".join(links)
        return found


def _unverified(messages: Sequence[AnyMessage]) -> str:
    """The fixed answer, in the language of the last user message."""
    last = next((m.text for m in reversed(messages) if isinstance(m, HumanMessage)), "")
    return UNVERIFIED_ANSWER[detect_language(last)]


def _events(prefix: str, kinds: Sequence[str]) -> list[str]:
    """One "prefix:kind" event per distinct kind, in order of appearance."""
    return [f"{prefix}:{kind}" for kind in dict.fromkeys(kinds)]


# Every field of a message that may repeat a tool call: the Responses API keeps the call in the
# content blocks too ("function_call" with its arguments as JSON), and others in additional_kwargs.
_AI_FIELDS = (
    "content",
    "tool_calls",
    "invalid_tool_calls",
    "additional_kwargs",
    "response_metadata",
)
_TOOL_FIELDS = ("content", "artifact")


def _scrubbed_tool_messages(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """Copies, with the same ids, of the tool calls and results that name a profile code."""
    scrubbed: list[AnyMessage] = []
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            fields = _AI_FIELDS
        elif isinstance(message, ToolMessage):
            fields = _TOOL_FIELDS
        else:
            continue
        update = {name: _scrub(getattr(message, name)) for name in fields}
        if any(update[name] != getattr(message, name) for name in fields):
            scrubbed.append(message.model_copy(update=update))
    return scrubbed


def _scrub(value: Any) -> Any:
    """value with every string in it scrubbed, walking dicts and lists."""
    if isinstance(value, str):
        return scrub_profile_codes(value)
    if isinstance(value, dict):
        return {key: _scrub(item) for key, item in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [_scrub(item) for item in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def _replace_messages(
    graph: CompiledStateGraph[MessagesState, None, MessagesState, MessagesState],
    config: RunnableConfig,
    messages: Sequence[AnyMessage],
) -> None:
    """Write messages into the thread; add_messages replaces those whose id it has.

    as_node="agent" routes to END, and no step is left pending, unless the last message has
    unanswered tool calls. The last one is the final answer or, in a failed turn, a tool result.
    """
    graph.update_state(config, {"messages": list(messages)}, as_node="agent")


def _close_orphan_tool_calls(
    graph: CompiledStateGraph[MessagesState, None, MessagesState, MessagesState],
    config: RunnableConfig,
) -> None:
    """Answer the tool calls left pending when the round limit stopped the graph.

    The API rejects a history with a tool call and no tool result, so without this the
    thread would fail on every later message.
    """
    messages = graph.get_state(config).values.get("messages", [])
    last = messages[-1] if messages else None
    if not isinstance(last, AIMessage) or not last.tool_calls:
        return
    closing = [
        ToolMessage(content=ORPHAN_TOOL_RESULT, tool_call_id=call["id"] or "")
        for call in last.tool_calls
    ]
    # as_node="tools": the checkpoint then looks like a finished tool round.
    graph.update_state(config, {"messages": closing}, as_node="tools")
