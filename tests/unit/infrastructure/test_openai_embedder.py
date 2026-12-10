"""Unit tests for OpenAIEmbedder with a fake OpenAI client: order, size checks and cost."""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import openai
import pytest
from openai import OpenAI

from sobreplano.domain.errors import EmbeddingError
from sobreplano.infrastructure.regulations.openai_embedder import OpenAIEmbedder, build_embedder
from sobreplano.infrastructure.settings import Settings


class FakeEmbeddings:
    def __init__(self, dimensions: int = 1536, error: Exception | None = None) -> None:
        self.dimensions = dimensions
        self.error = error
        self.requests: list[dict[str, Any]] = []

    def create(self, *, model: str, input: list[str]) -> SimpleNamespace:
        self.requests.append({"model": model, "input": input})
        if self.error is not None:
            raise self.error
        data = [
            SimpleNamespace(index=i, embedding=[float(i)] * self.dimensions)
            for i in reversed(range(len(input)))
        ]
        return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=1_000_000))


def embedder(embeddings: FakeEmbeddings) -> OpenAIEmbedder:
    client = cast(OpenAI, SimpleNamespace(embeddings=embeddings))
    return OpenAIEmbedder(client, "openai:text-embedding-3-small")


def test_vectors_come_back_in_input_order_with_tokens_and_cost() -> None:
    embeddings = FakeEmbeddings()
    batch = embedder(embeddings).embed(["uno", "dos"])
    assert [v[0] for v in batch.vectors] == [0.0, 1.0]
    assert embeddings.requests == [{"model": "text-embedding-3-small", "input": ["uno", "dos"]}]
    assert batch.call.model == "openai:text-embedding-3-small"
    assert (batch.call.input_tokens, batch.call.output_tokens) == (1_000_000, 0)
    assert batch.call.cost_usd == Decimal("0.02")


def test_vectors_of_another_size_are_refused() -> None:
    with pytest.raises(EmbeddingError, match="1536"):
        embedder(FakeEmbeddings(dimensions=3)).embed(["uno"])


def test_a_provider_error_becomes_an_embedding_error() -> None:
    error = openai.APIConnectionError(request=cast(Any, SimpleNamespace()))
    with pytest.raises(EmbeddingError, match="embedding request failed"):
        embedder(FakeEmbeddings(error=error)).embed(["uno"])


def test_only_openai_models_are_accepted() -> None:
    with pytest.raises(ValueError, match="openai:<model>"):
        OpenAIEmbedder(cast(OpenAI, SimpleNamespace()), "openrouter:x")


def test_without_an_api_key_there_is_no_embedder() -> None:
    settings = Settings(database_url="postgresql://x", openai_api_key=None)
    with pytest.raises(EmbeddingError, match="OPENAI_API_KEY"):
        build_embedder(settings)
