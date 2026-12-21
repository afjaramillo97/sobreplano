"""Unit tests for the regulations evals: the evals corpus, the retrieval set and its metrics."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.ports import EmbeddingBatch
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    PassageVersion,
    RetrievedPassage,
    SearchMode,
    validate_passage,
)
from sobreplano.evals.advisor.cases import load_cases
from sobreplano.evals.regulations.corpus import eval_brackets, eval_corpus, fichas_context
from sobreplano.evals.regulations.retrieval import (
    RetrievalCase,
    load_retrieval_cases,
    run_retrieval,
    unknown_expectations,
)

MODEL = "openai:text-embedding-3-small"


def test_the_evals_corpus_adds_the_injected_ficha_to_the_real_one() -> None:
    documents, wages = eval_corpus()
    slugs = [d.document.slug for d in documents]
    assert "decreto-1077-2015" in slugs and "eval-ficha-subsidio-sobre-plano" in slugs
    injected = next(d for d in documents if d.document.slug == "eval-ficha-subsidio-sobre-plano")
    # It would never pass the ingestion: that is the point of case R7.
    assert validate_passage(injected.passages[0].text) is None
    # The real wages travel with it; the watch adds a year by PR (SPEC 15c).
    assert {2024, 2025, 2026} <= {w.year for w in wages}


def test_the_fichas_context_has_every_ficha_and_no_norm() -> None:
    documents, _ = eval_corpus()
    context = fichas_context(documents)
    assert "Mi Casa Milagro" in context and "Subsidio de vivienda de las cajas" in context
    assert "ARTÍCULO 293" not in context


def test_every_expected_passage_of_the_retrieval_set_exists() -> None:
    cases = load_retrieval_cases()
    documents, _ = eval_corpus()
    assert unknown_expectations(cases, documents) == []
    assert len(cases) >= 30
    assert sum(case.as_of.year == 2025 for case in cases) == 5


def test_the_regulation_cases_are_dated() -> None:
    regulation = [case for case in load_cases() if case.category == "regulations"]
    assert [case.id for case in regulation] == [f"R{n}" for n in range(1, 11)]
    assert all(case.today == date(2026, 12, 10) for case in regulation)


def passage(slug: str, heading: str, version: int = 1) -> RetrievedPassage:
    document = LegalDocument(
        slug,
        DocumentKind.DECREE,
        "D",
        "M",
        DocumentStatus.IN_FORCE,
        "https://x.gov.co",
        date(2026, 1, 1),
    )
    return RetrievedPassage(
        document, PassageVersion(heading, version, "texto", date(2020, 1, 1)), 1.0
    )


class FakeEmbedder:
    model = MODEL

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        return EmbeddingBatch([[1.0]], LlmCall(MODEL, 5, 0, Decimal(0), None))


class FakeSearch:
    """Finds the expected passage second in hybrid mode and never in vector mode."""

    def search(
        self,
        query: str,
        query_vector: list[float] | None,
        as_of: date,
        *,
        mode: SearchMode,
        embedding_model: str,
        limit: int,
    ) -> list[RetrievedPassage]:
        if mode is SearchMode.VECTOR:
            return [passage("otro", "Artículo 9")]
        return [passage("otro", "Artículo 9"), passage("d", "Artículo 1", version=2)]


def test_recall_and_mrr_per_mode() -> None:
    cases = [
        RetrievalCase.model_validate(
            {
                "id": "Q1",
                "question": "q",
                "as_of": "2026-12-10",
                "expected": [{"document": "d", "heading": "Artículo 1", "version": 2}],
            }
        ),
        RetrievalCase.model_validate(
            {
                "id": "H1",
                "question": "q",
                "as_of": "2025-03-01",
                "expected": [{"document": "d", "heading": "Artículo 1", "version": 1}],
            }
        ),
    ]
    report = run_retrieval(
        cases, FakeSearch(), FakeEmbedder(), [SearchMode.VECTOR, SearchMode.HYBRID]
    )
    vector, hybrid = report.summaries
    assert (vector.recall, vector.mrr, vector.misses) == (0.0, 0.0, ["Q1", "H1"])
    assert (hybrid.recall, hybrid.mrr, hybrid.past_recall) == (0.5, 0.25, 0.0)
    assert report.embedding_tokens == 10  # one embedding per question, shared by the modes
    assert not report.passed(SearchMode.HYBRID)
    assert "| hybrid | 50.0% | 0.250 | 0.0% |" in report.to_markdown()


def test_the_evals_database_gets_the_subsidy_brackets() -> None:
    # caja_subsidy_bracket needs them for P1 to P9 (SPEC 15b).
    assert [b.bracket for b in eval_brackets()] == ["up_to_2", "over_2_up_to_4"]
