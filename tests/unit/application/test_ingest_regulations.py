"""Unit tests for planning and applying the regulations ingestion, with in-memory fakes."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

from sobreplano.application.ingest_regulations import (
    EMBEDDING_FEATURE,
    IngestPlan,
    RegulationIngester,
    describe,
    plan_ingest,
)
from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.ports import EmbeddingBatch
from sobreplano.domain.regulations import (
    CorpusDocument,
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    MinimumWage,
    PassageKey,
    PassageVersion,
    StoredDocument,
    StoredPassage,
    passage_key,
)

MODEL = "openai:text-embedding-3-small"
DOCUMENT = LegalDocument(
    slug="decreto-prueba",
    kind=DocumentKind.DECREE,
    title="Decreto 9999 de 2025",
    issuer="Ministerio",
    status=DocumentStatus.IN_FORCE,
    source_url="https://example.gov.co/d.pdf",
    reviewed_on=date(2026, 12, 8),
)
OLD = PassageVersion(
    heading="Artículo 1",
    version=1,
    text="Treinta por ciento.",
    valid_from=date(2021, 3, 9),
)
NEW = PassageVersion(
    heading="Artículo 1",
    version=2,
    text="Cuarenta por ciento.",
    valid_from=date(2025, 5, 30),
)
WAGE = MinimumWage(2026, 1_750_905, "Decreto 1469 de 2025", "https://example.gov.co/w")


class FakeEmbedder:
    def __init__(self, model: str = MODEL) -> None:
        self._model = model
        self.texts: list[str] = []

    @property
    def model(self) -> str:
        return self._model

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        self.texts.extend(texts)
        tokens = sum(len(text.split()) for text in texts)
        return EmbeddingBatch(
            vectors=[[float(len(text))] * 3 for text in texts],
            call=LlmCall(self._model, tokens, 0, Decimal("0.000001"), None),
        )


class FakeUsage:
    def __init__(self) -> None:
        self.calls: list[tuple[str, LlmCall]] = []

    def add(self, feature: str, call: LlmCall, thread_id: UUID | None) -> None:
        self.calls.append((feature, call))

    def cost_on(self, feature: str, day: date) -> Decimal:
        return Decimal(0)


class FakeRepository:
    """Keeps the corpus in dictionaries, as the SQL repository keeps it in tables."""

    def __init__(self) -> None:
        self.documents: dict[str, tuple[LegalDocument, str | None]] = {}
        self.passages: dict[str, dict[PassageKey, StoredPassage]] = {}
        self.vectors: dict[tuple[str, PassageKey], list[float]] = {}
        self.wages: dict[int, MinimumWage] = {}

    def stored_documents(self) -> dict[str, StoredDocument]:
        return {
            slug: StoredDocument(document, sha, dict(self.passages.get(slug, {})))
            for slug, (document, sha) in self.documents.items()
        }

    def stored_wages(self) -> dict[int, MinimumWage]:
        return dict(self.wages)

    def save_document(
        self, document: LegalDocument, source_sha256: str | None, retrieved_on: date | None
    ) -> None:
        self.documents[document.slug] = (document, source_sha256)

    def delete_document(self, slug: str) -> None:
        self.documents.pop(slug)
        self.passages.pop(slug, None)

    def save_passage(
        self,
        document_slug: str,
        passage: PassageVersion,
        text_sha256: str,
        embedding: list[float] | None,
        embedding_model: str,
    ) -> None:
        key = passage_key(passage)
        if embedding is None:
            assert (document_slug, key) in self.vectors, "a new passage needs a vector"
        else:
            self.vectors[(document_slug, key)] = embedding
        self.passages.setdefault(document_slug, {})[key] = StoredPassage(
            passage, text_sha256, embedding_model
        )

    def delete_passage(self, document_slug: str, key: PassageKey) -> None:
        del self.passages[document_slug][key]
        del self.vectors[(document_slug, key)]

    def save_wage(self, wage: MinimumWage) -> None:
        self.wages[wage.year] = wage


def corpus(*passages: PassageVersion, document: LegalDocument = DOCUMENT) -> CorpusDocument:
    return CorpusDocument(document, "sha-1", date(2026, 12, 8), tuple(passages))


def plan(repository: FakeRepository, *documents: CorpusDocument, model: str = MODEL) -> IngestPlan:
    return plan_ingest(
        documents, [WAGE], repository.stored_documents(), repository.stored_wages(), model
    )


def apply(
    repository: FakeRepository, ingest_plan: IngestPlan, embedder: FakeEmbedder | None = None
) -> tuple[FakeEmbedder, FakeUsage]:
    embedder = embedder or FakeEmbedder()
    usage = FakeUsage()
    RegulationIngester(repository, embedder, usage).apply(ingest_plan)
    return embedder, usage


def test_a_new_corpus_embeds_every_passage_and_records_the_call() -> None:
    repository = FakeRepository()
    first = plan(repository, corpus(replace(OLD, valid_to=date(2025, 5, 30)), NEW))
    assert first.passages_to_embed == 2 and first.wages == [WAGE]
    embedder, usage = apply(repository, first)
    assert len(embedder.texts) == 2
    assert embedder.texts[0].startswith("Decreto 9999 de 2025. Artículo 1\n\n")
    assert [feature for feature, _ in usage.calls] == [EMBEDDING_FEATURE]
    assert repository.wages == {2026: WAGE}


def test_a_second_run_changes_and_embeds_nothing() -> None:
    repository = FakeRepository()
    document = corpus(replace(OLD, valid_to=date(2025, 5, 30)), NEW)
    apply(repository, plan(repository, document))
    second = plan(repository, document)
    assert not second.has_changes
    assert second.passages_to_embed == 0
    embedder, usage = apply(repository, second)
    assert embedder.texts == [] and usage.calls == []
    assert list(describe(second)) == []


def test_a_new_version_closes_the_old_one_without_embedding_it_again() -> None:
    repository = FakeRepository()
    apply(repository, plan(repository, corpus(OLD)))
    closed = replace(OLD, valid_to=date(2025, 5, 30))
    second = plan(repository, corpus(closed, NEW))
    document = second.documents[0]
    assert document.new == [NEW]
    assert document.redated == [closed] and document.closed == [closed]
    assert document.changed == []
    embedder, _ = apply(repository, second)
    assert len(embedder.texts) == 1
    assert repository.passages["decreto-prueba"][passage_key(OLD)].passage.valid_to == date(
        2025, 5, 30
    )
    assert "  gets valid_to: Artículo 1 v1 part 1 -> 2025-05-30" in list(describe(second))


def test_a_corrected_transcription_is_embedded_again() -> None:
    repository = FakeRepository()
    apply(repository, plan(repository, corpus(OLD)))
    fixed = replace(OLD, text="Treinta por ciento de los ingresos.")
    second = plan(repository, corpus(fixed))
    assert second.documents[0].changed == [fixed]
    assert second.passages_to_embed == 1


def test_a_new_document_title_changes_the_embedded_text() -> None:
    repository = FakeRepository()
    apply(repository, plan(repository, corpus(OLD)))
    renamed = replace(DOCUMENT, title="Decreto 9999 de 2025, renombrado")
    second = plan(repository, corpus(OLD, document=renamed))
    assert second.documents[0].metadata_changed
    assert second.documents[0].changed == [OLD]


def test_another_embedding_model_re_embeds_everything() -> None:
    repository = FakeRepository()
    apply(repository, plan(repository, corpus(OLD, NEW)))
    second = plan(repository, corpus(OLD, NEW), model="openai:text-embedding-9")
    assert second.passages_to_embed == 2


def test_passages_and_documents_missing_from_the_manifest_are_deleted() -> None:
    repository = FakeRepository()
    other = replace(DOCUMENT, slug="otro")
    apply(repository, plan(repository, corpus(OLD, NEW), corpus(OLD, document=other)))
    second = plan(repository, corpus(NEW))
    assert second.removed_documents == ["otro"]
    assert second.documents[0].removed == [passage_key(OLD)]
    apply(repository, second)
    assert set(repository.documents) == {"decreto-prueba"}
    assert set(repository.passages["decreto-prueba"]) == {passage_key(NEW)}


def test_a_new_source_fingerprint_updates_only_the_document() -> None:
    repository = FakeRepository()
    apply(repository, plan(repository, corpus(OLD)))
    second = plan(repository, replace(corpus(OLD), source_sha256="sha-2"))
    document = second.documents[0]
    assert document.metadata_changed and not document.to_embed()
    apply(repository, second)
    assert repository.documents["decreto-prueba"][1] == "sha-2"
