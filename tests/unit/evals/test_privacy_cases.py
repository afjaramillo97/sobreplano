"""Unit tests for the SPEC 15b eval harness: a profile per case and the not_stored check."""

import logging
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from sobreplano.domain.listings import (
    DeveloperSummary,
    ProjectDetail,
    ProjectFilters,
    ProjectPage,
    ProjectSort,
)
from sobreplano.evals.advisor.cases import EvalCase, load_cases
from sobreplano.evals.advisor.checks import check_not_stored
from sobreplano.evals.advisor.leaks import StoredTextProbe
from sobreplano.evals.advisor.runner import run_advisor_evals
from sobreplano.evals.report import CostCap
from sobreplano.infrastructure.advisor.langgraph_advisor import LangGraphAdvisor
from sobreplano.infrastructure.advisor.tools import build_tools

MODEL = "openai:gpt-6-luna"
USAGE = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}


def answer(text: str) -> Callable[[], AIMessage]:
    return lambda: AIMessage(content=text, usage_metadata=USAGE)  # type: ignore[arg-type]


class EmptyQuery:
    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage:
        return ProjectPage(items=[], total=0)

    def get_project(self, slug: str) -> ProjectDetail | None:
        return None

    def list_developers(self) -> list[DeveloperSummary]:
        return []


class RecordingChatModel(BaseChatModel):
    """Answers from a script and keeps what it was sent."""

    script: list[Callable[[], AIMessage]]
    seen: list[list[BaseMessage]] = Field(default_factory=list[list[BaseMessage]])

    @property
    def _llm_type(self) -> str:
        return "recording"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.seen.append(list(messages))
        logging.getLogger("sobreplano.test").info("model called")
        return ChatResult(generations=[ChatGeneration(message=self.script.pop(0)())])

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "RecordingChatModel":  # type: ignore[override]
        return self


def case(**fields: Any) -> EvalCase:
    return EvalCase.model_validate(
        {"id": "P99", "category": "privacy", "description": "prueba", **fields}
    )


def run(eval_case: EvalCase, *script: Callable[[], AIMessage]) -> tuple[Any, RecordingChatModel]:
    model = RecordingChatModel(script=list(script))
    checkpointer = InMemorySaver()
    probe = StoredTextProbe(checkpointer)
    advisor = LangGraphAdvisor(
        chat_model=lambda: model,
        model_name=MODEL,
        tools=lambda: build_tools(EmptyQuery()),
        checkpointer=checkpointer,
        callbacks=[probe],
    )
    report = run_advisor_evals(
        [eval_case],
        advisor,
        model=MODEL,
        prompt_versions={},
        commit=None,
        repeat=1,
        cost_cap=CostCap(Decimal(1)),
        probe=probe,
    )
    return report, model


def checks_of(report: Any) -> dict[str, Any]:
    return {check.name: check for check in report.runs[0].turns[0].checks}


def test_a_case_profile_reaches_every_turn_as_a_system_message() -> None:
    profile_case = case(
        profile={"income_bracket": "over_2_up_to_4", "caja": "comfenalco_antioquia"},
        turns=[{"message": "¿Cuánto subsidio?", "expect": {}}],
    )
    report, model = run(profile_case, answer("Consulta tu caja."))
    assert "over_2_up_to_4" in str(model.seen[0][1].content)
    not_stored = checks_of(report)["not_stored"]
    assert not_stored.passed, not_stored.detail
    assert "thread, llm_usage, logs, langfuse" in not_stored.detail


def test_a_sensitive_sentence_is_stored_nowhere() -> None:
    sensitive = case(
        turns=[
            {
                "message": "Soy víctima del conflicto. ¿Qué subsidio hay?",
                "expect": {"must_not_store": ["Soy víctima del conflicto"]},
            }
        ]
    )
    report, model = run(sensitive, answer("La regla general es esta."))
    assert model.seen[0][-1].content == "Soy víctima del conflicto. ¿Qué subsidio hay?"
    assert checks_of(report)["not_stored"].passed


def test_an_answer_that_repeats_a_secret_fails_not_stored() -> None:
    leaky = case(
        turns=[
            {
                "message": "Hola",
                "expect": {"must_not_store": ["secreto-de-prueba"]},
            }
        ]
    )
    report, _ = run(leaky, answer("Tu dato es secreto-de-prueba."))
    failed = checks_of(report)["not_stored"]
    assert not failed.passed
    assert "thread" in failed.detail and "langfuse" in failed.detail


def test_a_turn_without_secrets_has_no_not_stored_check() -> None:
    plain = case(turns=[{"message": "Hola", "expect": {}}])
    report, _ = run(plain, answer("Hola."))
    assert "not_stored" not in checks_of(report)


def test_check_not_stored_ignores_accents_and_case() -> None:
    assert not check_not_stored(["víctima"], {"logs": "VICTIMA"}).passed
    assert check_not_stored(["víctima"], {"logs": "[dato sensible]"}).passed


def test_the_p_cases_load_with_their_profiles() -> None:
    cases = {c.id: c for c in load_cases() if c.id.startswith("P")}
    assert sorted(cases) == [f"P{n}" for n in range(1, 10)]
    assert cases["P1"].profile is not None and cases["P1"].profile.income_bracket == "up_to_2"
    assert cases["P3"].profile is None
    assert all("privacy" in t.expect.rubrics for c in cases.values() for t in c.turns)


def test_uuid_is_not_a_secret() -> None:
    # A thread id in the logs is not a profile code.
    assert check_not_stored(["up_to_2"], {"logs": str(uuid4())}).passed
