"""Ingest the regulations corpus: plan what changes against the stored corpus, then apply it.

Planning is pure and runs on every dry run. Applying embeds only the passages whose text
changed (or whose vector came from another model), so a second run embeds nothing (SPEC 15a).
The caja subsidy brackets travel with the corpus and must cite a passage of it (SPEC 15b).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from sobreplano.domain.ports import Embedder, LlmUsageRepository, RegulationCorpusRepository
from sobreplano.domain.regulations import (
    CorpusDocument,
    MinimumWage,
    PassageKey,
    PassageVersion,
    StoredDocument,
    embedding_input,
    passage_key,
)
from sobreplano.domain.scraping import text_sha256
from sobreplano.domain.subsidy import BracketKey, SubsidyBracket, bracket_key

EMBEDDING_BATCH_SIZE = 64
EMBEDDING_FEATURE = "embedding"


@dataclass(frozen=True)
class DocumentPlan:
    """What applying the manifest does to one document."""

    corpus: CorpusDocument
    is_new: bool
    metadata_changed: bool
    new: list[PassageVersion] = field(default_factory=list[PassageVersion])
    changed: list[PassageVersion] = field(default_factory=list[PassageVersion])  # new text
    redated: list[PassageVersion] = field(default_factory=list[PassageVersion])  # same text
    closed: list[PassageVersion] = field(default_factory=list[PassageVersion])  # got valid_to
    removed: list[PassageKey] = field(default_factory=list[PassageKey])

    @property
    def slug(self) -> str:
        """The document's slug."""
        return self.corpus.document.slug

    @property
    def has_changes(self) -> bool:
        """Whether applying the plan writes anything for this document."""
        return bool(
            self.is_new
            or self.metadata_changed
            or self.new
            or self.changed
            or self.redated
            or self.removed
        )

    def to_embed(self) -> list[PassageVersion]:
        """Passages that need a new vector: new ones and those whose text changed."""
        return [*self.new, *self.changed]


@dataclass(frozen=True)
class IngestPlan:
    """Every change between the manifest and the stored corpus."""

    documents: list[DocumentPlan]
    removed_documents: list[str]
    wages: list[MinimumWage]  # new or changed
    brackets: list[SubsidyBracket] = field(default_factory=list[SubsidyBracket])  # new or changed
    removed_brackets: list[BracketKey] = field(default_factory=list[BracketKey])

    @property
    def has_changes(self) -> bool:
        """Whether applying the plan writes anything at all."""
        return bool(
            self.removed_documents
            or self.wages
            or self.brackets
            or self.removed_brackets
            or any(d.has_changes for d in self.documents)
        )

    @property
    def passages_to_embed(self) -> int:
        """How many passage parts applying the plan sends to the embedder."""
        return sum(len(d.to_embed()) for d in self.documents)


@dataclass(frozen=True)
class IngestResult:
    """What an applied plan wrote."""

    embedded: int
    embedding_tokens: int
    passages_written: int
    passages_deleted: int


def plan_ingest(
    corpus: Sequence[CorpusDocument],
    wages: Sequence[MinimumWage],
    stored: dict[str, StoredDocument],
    stored_wages: dict[int, MinimumWage],
    embedding_model: str,
    brackets: Sequence[SubsidyBracket] = (),
    stored_brackets: Mapping[BracketKey, SubsidyBracket] | None = None,
) -> IngestPlan:
    """Compare the manifest with the stored corpus. Pure: reads and writes nothing.

    A passage whose stored vector came from another model counts as changed, so the corpus
    never mixes models. A stored bracket the manifest no longer has is removed.
    """
    stored_brackets = stored_brackets or {}
    wanted_brackets = {bracket_key(bracket) for bracket in brackets}
    plans = [
        _plan_document(item, stored.get(item.document.slug), embedding_model) for item in corpus
    ]
    wanted = {item.document.slug for item in corpus}
    return IngestPlan(
        documents=plans,
        removed_documents=sorted(slug for slug in stored if slug not in wanted),
        wages=[wage for wage in wages if stored_wages.get(wage.year) != wage],
        brackets=[b for b in brackets if stored_brackets.get(bracket_key(b)) != b],
        removed_brackets=sorted(key for key in stored_brackets if key not in wanted_brackets),
    )


def bracket_problems(
    brackets: Sequence[SubsidyBracket], passages: Mapping[str, Sequence[PassageVersion]]
) -> list[str]:
    """Brackets whose passage is not in the corpus for their whole validity, as messages.

    passages are the versions of each document of the manifest, by slug: after --apply they
    are exactly legal_passages, so a bracket that passes here cites a stored passage.
    """
    problems: list[str] = []
    for bracket in brackets:
        versions = [
            version
            for version in passages.get(bracket.document_slug, ())
            if version.heading == bracket.heading
        ]
        if not any(_covers(version, bracket) for version in versions):
            problems.append(
                f"subsidy bracket {bracket.bracket} from {bracket.valid_from}: no version of "
                f"{bracket.document_slug!r} {bracket.heading!r} is in force for all of it"
            )
    return problems


def _covers(version: PassageVersion, bracket: SubsidyBracket) -> bool:
    starts_before = version.valid_from <= bracket.valid_from
    if version.valid_to is None:
        return starts_before
    return starts_before and bracket.valid_to is not None and bracket.valid_to <= version.valid_to


class RegulationIngester:
    """Writes a plan: documents, wages, then passages with fresh vectors where needed."""

    def __init__(
        self,
        repository: RegulationCorpusRepository,
        embedder: Embedder,
        usage: LlmUsageRepository,
    ) -> None:
        self._repository = repository
        self._embedder = embedder
        self._usage = usage

    def apply(self, plan: IngestPlan) -> IngestResult:
        """Write every change of the plan. Flushes; the caller commits.

        Raises:
            EmbeddingError: if the embedder fails; nothing is committed by this method.
        """
        for slug in plan.removed_documents:
            self._repository.delete_document(slug)
        for wage in plan.wages:
            self._repository.save_wage(wage)
        for key in plan.removed_brackets:
            self._repository.delete_bracket(key)
        for bracket in plan.brackets:
            self._repository.save_bracket(bracket)
        embedded = tokens = written = deleted = 0
        for document_plan in plan.documents:
            if not document_plan.has_changes:
                continue
            corpus = document_plan.corpus
            self._repository.save_document(
                corpus.document, corpus.source_sha256, corpus.retrieved_on
            )
            for key in document_plan.removed:
                self._repository.delete_passage(document_plan.slug, key)
                deleted += 1
            to_embed = document_plan.to_embed()
            vectors, used = self._embed(corpus, to_embed)
            embedded += len(to_embed)
            tokens += used
            for passage, vector in zip(to_embed, vectors, strict=True):
                self._save(corpus, passage, vector)
            for passage in document_plan.redated:
                self._save(corpus, passage, None)
            written += len(to_embed) + len(document_plan.redated)
        return IngestResult(
            embedded=embedded,
            embedding_tokens=tokens,
            passages_written=written,
            passages_deleted=deleted,
        )

    def _embed(
        self, corpus: CorpusDocument, passages: list[PassageVersion]
    ) -> tuple[list[list[float]], int]:
        vectors: list[list[float]] = []
        tokens = 0
        texts = [embedding_input(corpus.document, passage) for passage in passages]
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = self._embedder.embed(texts[start : start + EMBEDDING_BATCH_SIZE])
            self._usage.add(EMBEDDING_FEATURE, batch.call, None)
            vectors.extend(batch.vectors)
            tokens += batch.call.input_tokens
        return vectors, tokens

    def _save(
        self, corpus: CorpusDocument, passage: PassageVersion, vector: list[float] | None
    ) -> None:
        self._repository.save_passage(
            corpus.document.slug,
            passage,
            text_sha256(embedding_input(corpus.document, passage)),
            vector,
            self._embedder.model,
        )


def _plan_document(
    corpus: CorpusDocument, stored: StoredDocument | None, embedding_model: str
) -> DocumentPlan:
    if stored is None:
        return DocumentPlan(
            corpus=corpus, is_new=True, metadata_changed=False, new=list(corpus.passages)
        )
    plan = DocumentPlan(
        corpus=corpus,
        is_new=False,
        metadata_changed=stored.document != corpus.document
        or stored.source_sha256 != corpus.source_sha256,
    )
    wanted: set[PassageKey] = set()
    for passage in corpus.passages:
        key = passage_key(passage)
        wanted.add(key)
        old = stored.passages.get(key)
        if old is None:
            plan.new.append(passage)
        elif (
            old.text_sha256 != text_sha256(embedding_input(corpus.document, passage))
            or old.embedding_model != embedding_model
        ):
            plan.changed.append(passage)
        elif _dates_or_origin(old.passage) != _dates_or_origin(passage):
            plan.redated.append(passage)
        if old is not None and old.passage.valid_to is None and passage.valid_to is not None:
            plan.closed.append(passage)
    plan.removed.extend(sorted(key for key in stored.passages if key not in wanted))
    return plan


def _dates_or_origin(passage: PassageVersion) -> tuple[object, ...]:
    return (passage.valid_from, passage.valid_to, passage.amended_by, passage.source_url)


def describe(plan: IngestPlan) -> Iterable[str]:
    """Human-readable lines of a plan, for the dry run."""
    for slug in plan.removed_documents:
        yield f"- {slug}: deleted with its passages"
    for wage in plan.wages:
        yield f"+ minimum wage {wage.year}: {wage.amount_cop} ({wage.decree})"
    for bracket, valid_from in plan.removed_brackets:
        yield f"- subsidy bracket {bracket} from {valid_from}: deleted"
    for b in plan.brackets:
        yield (
            f"+ subsidy bracket {b.bracket} from {b.valid_from}: income ({b.min_income_smmlv}, "
            f"{b.max_income_smmlv}] SMMLV, up to {b.max_subsidy_smmlv} SMMLV "
            f"({b.document_slug}, {b.heading})"
        )
    for document in plan.documents:
        if not document.has_changes:
            continue
        status = "new" if document.is_new else "changes"
        yield f"{document.slug} ({status})"
        for label, passages in (
            ("new", document.new),
            ("text changes", document.changed),
            ("dates or origin change", document.redated),
            ("gets valid_to", document.closed),
        ):
            for passage in passages:
                extra = f" -> {passage.valid_to}" if label == "gets valid_to" else ""
                yield f"  {label}: {_label(passage)}{extra}"
        for heading, version, part in document.removed:
            yield f"  deleted: {heading} v{version} part {part}"


def _label(passage: PassageVersion) -> str:
    return f"{passage.heading} v{passage.version} part {passage.part}"
