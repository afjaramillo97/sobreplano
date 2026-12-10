"""Unit tests for RegulationRetriever: query embedding, usage record and the context budget."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from sobreplano.application.regulation_search import RegulationRetriever
from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.ports import EmbeddingBatch
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    PassageVersion,
    RetrievedPassage,
    SearchMode,
)

MODEL = "openai:text-embedding-3-small"
DOCUMENT = LegalDocument(
    slug="d",
    kind=DocumentKind.DECREE,
    title="Decreto",
    issuer="Ministerio",
    status=DocumentStatus.IN_FORCE,
    source_url="https://example.gov.co/d.pdf",
    reviewed_on=date(2026, 12, 8),
)


def found(words: int, count: int) -> list[RetrievedPassage]:
    return [
        RetrievedPassage(
            DOCUMENT,
            PassageVersion(f"Artículo {n}", 1, "palabra " * words, date(2020, 1, 1)),
            1.0 / (n + 1),
        )
        for n in range(count)
    ]


class FakeSearch:
    def __init__(self, result: list[RetrievedPassage]) -> None:
        self.result = result
        self.calls: list[tuple[str, list[float] | None, date, SearchMode, str, int]] = []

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
        self.calls.append((query, query_vector, as_of, mode, embedding_model, limit))
        return self.result


class FakeEmbedder:
    model = MODEL

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        return EmbeddingBatch([[0.5] * 3], LlmCall(MODEL, 7, 0, Decimal("0.0000001"), None))


class FakeUsage:
    def __init__(self) -> None:
        self.features: list[str] = []

    def add(self, feature: str, call: LlmCall, thread_id: UUID | None) -> None:
        self.features.append(feature)

    def cost_on(self, feature: str, day: date) -> Decimal:
        return Decimal(0)


def test_the_question_is_embedded_once_and_the_call_recorded() -> None:
    search, usage = FakeSearch(found(10, 3)), FakeUsage()
    result = RegulationRetriever(search, FakeEmbedder(), usage).retrieve("tope", date(2025, 3, 1))
    assert len(result) == 3
    assert search.calls == [("tope", [0.5] * 3, date(2025, 3, 1), SearchMode.HYBRID, MODEL, 6)]
    assert usage.features == ["embedding"]


def test_at_most_six_passages_and_about_two_thousand_tokens() -> None:
    retriever = RegulationRetriever(FakeSearch(found(10, 9)), FakeEmbedder(), FakeUsage())
    assert len(retriever.retrieve("q", date(2026, 1, 1))) == 6
    # Each passage is about 800 tokens ("palabra " is 8 characters): two fit, a third does not.
    retriever = RegulationRetriever(FakeSearch(found(400, 6)), FakeEmbedder(), FakeUsage())
    assert len(retriever.retrieve("q", date(2026, 1, 1))) == 2


def test_the_best_passage_is_kept_even_alone_over_the_budget() -> None:
    retriever = RegulationRetriever(FakeSearch(found(5_000, 2)), FakeEmbedder(), FakeUsage())
    assert [p.passage.heading for p in retriever.retrieve("q", date(2026, 1, 1))] == ["Artículo 0"]


def test_the_context_mode_neither_embeds_nor_trims() -> None:
    search, usage = FakeSearch(found(400, 10)), FakeUsage()
    result = RegulationRetriever(search, FakeEmbedder(), usage).retrieve(
        "q", date(2026, 1, 1), SearchMode.CONTEXT
    )
    assert len(result) == 10
    assert usage.features == []
    assert search.calls[0][1] is None
