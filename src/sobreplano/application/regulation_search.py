"""Search the regulations corpus for a question on a date: the port and the retrieval use case.

Three modes, the variants SPEC 15a compares: every ficha in context (no search), vectors only,
and hybrid (vectors plus Spanish full text, fused with reciprocal rank fusion).
"""

from datetime import date
from typing import Protocol

from sobreplano.domain.ports import Embedder, LlmUsageRepository
from sobreplano.domain.regulations import RetrievedPassage, SearchMode, estimate_tokens

MAX_PASSAGES = 6
MAX_CONTEXT_TOKENS = 2_000  # what one search may add to the advisor's input
EMBEDDING_FEATURE = "embedding"


class RegulationSearch(Protocol):
    """Ranked passages in force on as_of; drafts and announcements always qualify."""

    def search(
        self,
        query: str,
        query_vector: list[float] | None,  # None only in CONTEXT mode
        as_of: date,
        *,
        mode: SearchMode,
        embedding_model: str,
        limit: int,
    ) -> list[RetrievedPassage]: ...  # RegulationSearchError if the corpus mixes models


class RegulationRetriever:
    """Embeds the question, searches, and trims the result to the advisor's budget."""

    def __init__(
        self,
        search: RegulationSearch,
        embedder: Embedder,
        usage: LlmUsageRepository,
        *,
        max_passages: int = MAX_PASSAGES,
        max_tokens: int = MAX_CONTEXT_TOKENS,
    ) -> None:
        self._search = search
        self._embedder = embedder
        self._usage = usage
        self._max_passages = max_passages
        self._max_tokens = max_tokens

    def retrieve(
        self, query: str, as_of: date, mode: SearchMode = SearchMode.HYBRID
    ) -> list[RetrievedPassage]:
        """At most max_passages passages and about max_tokens tokens, best first.

        The first passage is always kept, even if it alone passes the token budget. The CONTEXT
        mode returns every ficha and is not trimmed: it is the "everything in context" variant.

        Raises:
            EmbeddingError: if the question cannot be embedded.
            RegulationSearchError: if the corpus was embedded with another model.
        """
        vector: list[float] | None = None
        if mode is not SearchMode.CONTEXT:
            batch = self._embedder.embed([query])
            self._usage.add(EMBEDDING_FEATURE, batch.call, None)
            vector = batch.vectors[0]
        found = self._search.search(
            query,
            vector,
            as_of,
            mode=mode,
            embedding_model=self._embedder.model,
            limit=self._max_passages if mode is not SearchMode.CONTEXT else 1_000,
        )
        if mode is SearchMode.CONTEXT:
            return found
        return trim_to_budget(found, self._max_passages, self._max_tokens)


def trim_to_budget(
    found: list[RetrievedPassage],
    max_passages: int = MAX_PASSAGES,
    max_tokens: int = MAX_CONTEXT_TOKENS,
) -> list[RetrievedPassage]:
    """The best passages that fit max_passages and about max_tokens; the first always stays."""
    kept: list[RetrievedPassage] = []
    tokens = 0
    for item in found[:max_passages]:
        cost = estimate_tokens(item.passage.text)
        if kept and tokens + cost > max_tokens:
            break
        kept.append(item)
        tokens += cost
    return kept
