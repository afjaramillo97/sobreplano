"""Wires the advisor: agent, tools, repositories and limits for one database session.

Kept apart from composition.py so the scraper Lambda, which has no advisor dependencies,
never imports LangGraph.
"""

from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from langgraph.checkpoint.base import BaseCheckpointSaver
from sqlalchemy.orm import Session

from sobreplano.application.ask_advisor import AskAdvisor
from sobreplano.application.regulation_search import RegulationRetriever
from sobreplano.domain.errors import EmbeddingError
from sobreplano.domain.ports import Embedder
from sobreplano.infrastructure.advisor.chat_models import build_chat_model
from sobreplano.infrastructure.advisor.langgraph_advisor import LangGraphAdvisor
from sobreplano.infrastructure.advisor.tools import RegulationTools, build_tools
from sobreplano.infrastructure.advisor.tracing import langfuse_callbacks
from sobreplano.infrastructure.db.advisor_thread_repository import SqlAdvisorThreadRepository
from sobreplano.infrastructure.db.llm_usage_repository import SqlLlmUsageRepository
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.db.regulation_search import (
    SqlRegulationCatalog,
    SqlRegulationSearch,
)
from sobreplano.infrastructure.regulations.openai_embedder import (
    UnavailableEmbedder,
    build_embedder,
)
from sobreplano.infrastructure.settings import Settings

BOGOTA = ZoneInfo("America/Bogota")


def build_ask_advisor(
    settings: Settings,
    session: Session,
    checkpointer: BaseCheckpointSaver[Any],
    *,
    source: Literal["api", "cli"],
) -> AskAdvisor:
    """The AskAdvisor use case over session; the chat model is built on the first message.

    source becomes a Langfuse tag, so traces from the API and the terminal can be told apart.
    """
    agent = LangGraphAdvisor(
        chat_model=lambda: build_chat_model(settings),
        model_name=settings.advisor_model,
        tools=lambda: build_tools(
            SqlProjectListingQuery(session), build_regulation_tools(settings, session)
        ),
        checkpointer=checkpointer,
        callbacks=langfuse_callbacks(settings),
        tags=[source],
    )
    return AskAdvisor(
        agent=agent,
        usage=SqlLlmUsageRepository(session),
        threads=SqlAdvisorThreadRepository(session),
        daily_budget_usd=settings.advisor_daily_budget_usd,
        max_turns=settings.advisor_max_turns,
    )


def build_regulation_tools(settings: Settings, session: Session) -> RegulationTools:
    """search_regulations, smmlv_to_cop and caja_subsidy_bracket over session, dated by today
    in Bogotá.

    Without an OpenAI key the search answers that it is unavailable; smmlv_to_cop still works.
    """
    embedder: Embedder
    try:
        embedder = build_embedder(settings)
    except EmbeddingError:
        embedder = UnavailableEmbedder(settings.embedding_model)
    retriever = RegulationRetriever(
        SqlRegulationSearch(session), embedder, SqlLlmUsageRepository(session)
    )
    catalog = SqlRegulationCatalog(session)
    return RegulationTools(
        retriever=retriever,
        wages=catalog,
        brackets=catalog,
        today=lambda: today_in_bogota().date(),
        mode=settings.regulation_search_mode,
    )


def today_in_bogota() -> datetime:
    """Now in America/Bogota; its date is the day the advisor budget is counted on."""
    return datetime.now(BOGOTA)
