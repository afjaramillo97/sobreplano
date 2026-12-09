"""Embedder over OpenAI's embeddings API (SPEC 15a)."""

from collections.abc import Sequence
from decimal import Decimal

import openai
from openai import OpenAI

from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import EmbeddingError
from sobreplano.domain.ports import EmbeddingBatch
from sobreplano.infrastructure.db.models import EMBEDDING_DIMENSIONS
from sobreplano.infrastructure.llm.providers import REQUEST_TIMEOUT_SECONDS, estimate_cost_usd
from sobreplano.infrastructure.settings import Settings

PROVIDER = "openai"


class OpenAIEmbedder:
    """Embeds texts with one OpenAI model; every call reports its tokens and cost."""

    def __init__(self, client: OpenAI, model: str) -> None:
        provider, _, name = model.partition(":")
        if provider != PROVIDER or not name:
            raise ValueError(f"embedding model must be 'openai:<model>', got {model!r}")
        self._client = client
        self._model = model
        self._name = name

    @property
    def model(self) -> str:
        """The configured "provider:model"."""
        return self._model

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        """Vectors for texts, in order.

        Raises:
            EmbeddingError: if the API fails or returns vectors of another size or count.
        """
        try:
            response = self._client.embeddings.create(model=self._name, input=list(texts))
        except openai.OpenAIError as error:
            raise EmbeddingError(f"embedding request failed: {error}") from error
        vectors = [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
            raise EmbeddingError(
                f"expected {len(texts)} vectors of {EMBEDDING_DIMENSIONS} dimensions"
            )
        tokens = response.usage.prompt_tokens
        cost = estimate_cost_usd(self._model, tokens, 0)
        return EmbeddingBatch(
            vectors=vectors,
            call=LlmCall(
                model=self._model,
                input_tokens=tokens,
                output_tokens=0,
                cost_usd=None if cost is None else Decimal(str(cost)),
                prompt_version=None,
            ),
        )


class UnavailableEmbedder:
    """Stands in when there is no API key: every call fails, so the search says so."""

    def __init__(self, model: str) -> None:
        self._model = model

    @property
    def model(self) -> str:
        """The configured "provider:model"."""
        return self._model

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        """Never embeds.

        Raises:
            EmbeddingError: always.
        """
        raise EmbeddingError("OPENAI_API_KEY is not set: embeddings cannot be computed")


def build_embedder(settings: Settings) -> OpenAIEmbedder:
    """The embedder for settings.embedding_model.

    Raises:
        EmbeddingError: without OPENAI_API_KEY.
        ValueError: if embedding_model is not an OpenAI model.
    """
    if settings.openai_api_key is None:
        raise EmbeddingError("OPENAI_API_KEY is not set: embeddings cannot be computed")
    client = OpenAI(
        api_key=settings.openai_api_key.get_secret_value(), timeout=REQUEST_TIMEOUT_SECONDS
    )
    return OpenAIEmbedder(client, settings.embedding_model)
