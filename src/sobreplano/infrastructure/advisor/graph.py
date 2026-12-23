"""The advisor's LangGraph loop, built by hand: model node, ToolNode and tools_condition."""

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver

# langgraph.graph ships no stubs, and its builder overloads mention a generic CachePolicy that
# pyright strict reports as partly unknown; the ignores below are only for that.
from langgraph.graph import START, MessagesState, StateGraph  # pyright: ignore[reportMissingTypeStubs]
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]
from langgraph.prebuilt import ToolNode, tools_condition

from sobreplano.infrastructure.advisor.tools import handle_tool_error
from sobreplano.infrastructure.llm.prompt_store import APP_PROMPTS, load_prompt

MAX_TOOL_ROUNDS = 5
# One step per agent call and one per tool round: 5 rounds plus the final answer.
RECURSION_LIMIT = 2 * MAX_TOOL_ROUNDS + 1
MAX_QUESTIONS_IN_CONTEXT = 8
# Scope, language, sources and what the advisor must never do.
SYSTEM_PROMPT = load_prompt(APP_PROMPTS, "advisor_system")


def recent_messages(messages: Sequence[AnyMessage], questions: int) -> list[AnyMessage]:
    """The messages from the `questions`-th last user message on.

    Cutting at a user message never leaves a tool call without its tool result, which the
    API would reject.
    """
    user_indexes = [i for i, message in enumerate(messages) if isinstance(message, HumanMessage)]
    if len(user_indexes) <= questions:
        return list(messages)
    return list(messages[user_indexes[-questions] :])


def with_question(
    messages: Sequence[AnyMessage], question: HumanMessage | None
) -> list[AnyMessage]:
    """messages with question in place of the one that has its id."""
    if question is None:
        return list(messages)
    return [question if message.id == question.id else message for message in messages]


def build_advisor_graph(
    chat_model: BaseChatModel,
    tools: Sequence[BaseTool],
    checkpointer: BaseCheckpointSaver[Any],
    extra_context: str = "",
    turn_context: str = "",
    question: HumanMessage | None = None,
) -> CompiledStateGraph[MessagesState, None, MessagesState, MessagesState]:
    """START → agent → (tools → agent)* → END, with memory per thread_id in checkpointer.

    Compiled per request, because the tools carry that request's database session.
    extra_context, if given, follows the system prompt as a second system message: the
    evals use it for the "every ficha in context" variant (SPEC 15a); production sends none.
    turn_context (the subsidy profile, SPEC 15b) comes next, also as a system message: the
    model reads it on every call of the turn, and it never enters the checkpointed thread.
    question, if given, is what the model reads in place of the thread's message with its id:
    the thread holds the redacted one from its first checkpoint.
    """
    model = chat_model.bind_tools(tools)
    system = [SystemMessage(SYSTEM_PROMPT.text)]
    for text in (extra_context, turn_context):
        if text:
            system.append(SystemMessage(text))

    def agent(state: MessagesState) -> dict[str, list[BaseMessage]]:
        messages = with_question(state["messages"], question)
        context = recent_messages(messages, MAX_QUESTIONS_IN_CONTEXT)
        return {"messages": [model.invoke([*system, *context])]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", agent)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node(  # pyright: ignore[reportUnknownMemberType]
        "tools", ToolNode(tools, handle_tool_errors=handle_tool_error)
    )
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=checkpointer)  # pyright: ignore[reportUnknownMemberType]
