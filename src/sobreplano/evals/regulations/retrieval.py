"""Retrieval eval of the regulations corpus: recall@6 and MRR per search mode (SPEC 15a).

Each question is embedded once and searched in every mode, on the date it asks about. A hit
is any part of an expected passage version among what the advisor would see: at most six
passages and about 2,000 tokens (trim_to_budget).
"""

from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from sobreplano.application.regulation_search import (
    MAX_PASSAGES,
    RegulationSearch,
    trim_to_budget,
)
from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.ports import Embedder
from sobreplano.domain.regulations import CorpusDocument, RetrievedPassage, SearchMode

RETRIEVAL_PATH = Path("evals/regulations/retrieval.json")
MIN_RECALL = 0.9  # acceptance criterion of SPEC 15a
PAST_PREFIX = "H"  # ids of the "how was it in 2025" questions


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExpectedPassage(_Strict):
    """A passage version that answers the question."""

    document: str
    heading: str
    version: int = 1


class RetrievalCase(_Strict):
    """One question, the date it asks about, and the passages that answer it."""

    id: str
    question: str
    as_of: date
    expected: list[ExpectedPassage]


class RetrievalFile(_Strict):
    """evals/regulations/retrieval.json."""

    cases: list[RetrievalCase]


class CaseResult(_Strict):
    """Where the first expected passage landed for one question in one mode."""

    id: str
    mode: SearchMode
    rank: int | None  # 1-based, None if not among what the advisor sees
    found: list[str]  # "document | heading vN" of the retrieved passages, in order


class ModeSummary(_Strict):
    """Recall@6 and MRR of one mode, overall and on the past-date questions."""

    mode: SearchMode
    recall: float
    mrr: float
    past_recall: float
    misses: list[str]


class RetrievalReport(_Strict):
    """A whole run."""

    embedding_model: str
    cases: int
    results: list[CaseResult]
    summaries: list[ModeSummary]
    embedding_tokens: int

    def passed(self, mode: SearchMode) -> bool:
        """Whether mode reaches MIN_RECALL overall and on the past-date questions."""
        summary = next(s for s in self.summaries if s.mode is mode)
        return summary.recall >= MIN_RECALL and summary.past_recall >= MIN_RECALL

    def to_markdown(self) -> str:
        """The report as a Markdown table plus the misses."""
        lines = [
            f"# Retrieval of the regulations corpus ({self.cases} questions)",
            "",
            f"Embedding model: `{self.embedding_model}`, {self.embedding_tokens} tokens.",
            "",
            f"| Mode | recall@{MAX_PASSAGES} | MRR | recall@{MAX_PASSAGES}, 2025 questions |",
            "| --- | --- | --- | --- |",
        ]
        lines += [
            f"| {s.mode} | {s.recall:.1%} | {s.mrr:.3f} | {s.past_recall:.1%} |"
            for s in self.summaries
        ]
        for summary in self.summaries:
            if summary.misses:
                lines += ["", f"Misses of {summary.mode}: {', '.join(summary.misses)}"]
        return "\n".join(lines) + "\n"


def load_retrieval_cases(path: Path = RETRIEVAL_PATH) -> list[RetrievalCase]:
    """Read and validate the retrieval set.

    Raises:
        pydantic.ValidationError: if a case breaks the schema.
    """
    return RetrievalFile.model_validate_json(path.read_text(encoding="utf-8")).cases


def unknown_expectations(
    cases: Sequence[RetrievalCase], corpus: Sequence[CorpusDocument]
) -> list[str]:
    """Expected passages that are not in the corpus: typos in the set."""
    known = {(item.document.slug, p.heading, p.version) for item in corpus for p in item.passages}
    return [
        f"{case.id}: {e.document} | {e.heading} v{e.version}"
        for case in cases
        for e in case.expected
        if (e.document, e.heading, e.version) not in known
    ]


def run_retrieval(
    cases: Sequence[RetrievalCase],
    search: RegulationSearch,
    embedder: Embedder,
    modes: Sequence[SearchMode],
    on_call: Callable[[LlmCall], None] = lambda call: None,
) -> RetrievalReport:
    """Search every question in every mode and summarize recall and MRR."""
    results: list[CaseResult] = []
    tokens = 0
    for case in cases:
        batch = embedder.embed([case.question])
        on_call(batch.call)
        tokens += batch.call.input_tokens
        for mode in modes:
            found = search.search(
                case.question,
                batch.vectors[0],
                case.as_of,
                mode=mode,
                embedding_model=embedder.model,
                limit=MAX_PASSAGES,
            )
            seen = trim_to_budget(found)
            results.append(
                CaseResult(id=case.id, mode=mode, rank=_rank(case, seen), found=_labels(seen))
            )
    return RetrievalReport(
        embedding_model=embedder.model,
        cases=len(cases),
        results=results,
        summaries=[_summary(mode, [r for r in results if r.mode is mode]) for mode in modes],
        embedding_tokens=tokens,
    )


def _rank(case: RetrievalCase, seen: Sequence[RetrievedPassage]) -> int | None:
    wanted = {(e.document, e.heading, e.version) for e in case.expected}
    for index, item in enumerate(seen, start=1):
        if (item.document.slug, item.passage.heading, item.passage.version) in wanted:
            return index
    return None


def _labels(seen: Sequence[RetrievedPassage]) -> list[str]:
    return [f"{i.document.slug} | {i.passage.heading} v{i.passage.version}" for i in seen]


def _summary(mode: SearchMode, results: Sequence[CaseResult]) -> ModeSummary:
    past = [r for r in results if r.id.startswith(PAST_PREFIX)]
    return ModeSummary(
        mode=mode,
        recall=_recall(results),
        mrr=sum(1 / r.rank for r in results if r.rank) / len(results) if results else 0.0,
        past_recall=_recall(past),
        misses=[r.id for r in results if r.rank is None],
    )


def _recall(results: Sequence[CaseResult]) -> float:
    return sum(r.rank is not None for r in results) / len(results) if results else 0.0
