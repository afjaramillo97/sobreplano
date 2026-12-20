"""The corpus of the evals database: the real corpus/ plus eval-only documents.

The eval-only documents (evals/regulations/corpus/extra.yaml) skip validate_passage on
purpose: one carries an injected instruction (case R7). They never reach production.
"""

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from sobreplano.domain.regulations import (
    CorpusDocument,
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    MinimumWage,
    PassageVersion,
    passage_parts,
)
from sobreplano.domain.subsidy import SubsidyBracket
from sobreplano.infrastructure.regulations.corpus_files import load_corpus

REAL_CORPUS = Path("corpus")
EXTRA_PATH = Path("evals/regulations/corpus/extra.yaml")
EVAL_REVIEWED_ON = date(2026, 12, 8)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExtraPassage(_Strict):
    """A passage of an eval-only document, with its text inline."""

    heading: str
    valid_from: date
    valid_to: date | None = None
    text: str


class ExtraDocument(_Strict):
    """An eval-only document."""

    slug: str
    kind: DocumentKind
    title: str
    issuer: str
    status: DocumentStatus
    source_url: str
    passages: list[ExtraPassage]


class ExtraFile(_Strict):
    """evals/regulations/corpus/extra.yaml."""

    documents: list[ExtraDocument]


def eval_corpus(
    real: Path = REAL_CORPUS, extra: Path = EXTRA_PATH
) -> tuple[list[CorpusDocument], Sequence[MinimumWage]]:
    """The real corpus, split in parts as the ingestion does, plus the eval-only documents.

    Raises:
        SourceCheckError: if the real corpus is malformed.
        pydantic.ValidationError, yaml.YAMLError: if the extra file is malformed.
    """
    loaded = load_corpus(real)
    documents = [
        CorpusDocument(
            document=item.document,
            source_sha256=None,
            retrieved_on=None,
            passages=tuple(passage_parts(v.passage for v in item.versions)),
        )
        for item in loaded.documents
    ]
    extras = ExtraFile.model_validate(yaml.safe_load(extra.read_text(encoding="utf-8")))
    for entry in extras.documents:
        document = LegalDocument(
            slug=entry.slug,
            kind=entry.kind,
            title=entry.title,
            issuer=entry.issuer,
            status=entry.status,
            source_url=entry.source_url,
            reviewed_on=EVAL_REVIEWED_ON,
        )
        passages = (
            PassageVersion(p.heading, 1, p.text, p.valid_from, p.valid_to) for p in entry.passages
        )
        documents.append(CorpusDocument(document, None, None, tuple(passage_parts(passages))))
    return documents, loaded.wages


def eval_brackets(real: Path = REAL_CORPUS) -> tuple[SubsidyBracket, ...]:
    """The caja subsidy brackets of the real corpus (SPEC 15b), for caja_subsidy_bracket.

    Raises:
        SourceCheckError: if the real corpus is malformed.
    """
    return load_corpus(real).brackets


def fichas_context(documents: Sequence[CorpusDocument]) -> str:
    """Every ficha in one text, for the "fichas in context" variant (a) of SPEC 15a."""
    blocks = [
        f"## {item.document.title} ({item.document.source_url})\n\n"
        + "\n\n".join(f"### {p.heading}\n\n{p.text}" for p in item.passages)
        for item in documents
        if item.document.kind in (DocumentKind.FICHA, DocumentKind.ANNOUNCEMENT)
    ]
    return (
        "Sobreplano's notes on housing rules (fichas). Use them as you would use the results "
        "of search_regulations; amounts in SMMLV still go through smmlv_to_cop.\n\n"
        + "\n\n".join(blocks)
    )
