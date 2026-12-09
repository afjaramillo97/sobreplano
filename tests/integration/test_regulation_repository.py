"""Integration tests for the corpus tables: round trip, updates without a vector, idempotency."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sobreplano.application.ingest_regulations import RegulationIngester, plan_ingest
from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.ports import EmbeddingBatch
from sobreplano.domain.regulations import (
    CorpusDocument,
    DocumentKind,
    DocumentStatus,
    FichaSource,
    LegalDocument,
    MinimumWage,
    PassageVersion,
)
from sobreplano.infrastructure.db.llm_usage_repository import SqlLlmUsageRepository
from sobreplano.infrastructure.db.models import LegalDocumentRow, LegalPassageRow, LlmUsageRow
from sobreplano.infrastructure.db.regulation_repository import SqlRegulationCorpusRepository

pytestmark = pytest.mark.integration

MODEL = "openai:text-embedding-3-small"
DOCUMENT = LegalDocument(
    slug="test-decreto-0583-2025",
    kind=DocumentKind.DECREE,
    title="Decreto 0583 de 2025",
    issuer="Ministerio de Vivienda",
    status=DocumentStatus.IN_FORCE,
    source_url="https://www.minvivienda.gov.co/0583.pdf",
    reviewed_on=date(2026, 12, 8),
    number="0583",
    issued_on=date(2025, 5, 28),
    review_by=date(2027, 3, 31),
)
FICHA = LegalDocument(
    slug="test-ficha",
    kind=DocumentKind.FICHA,
    title="Ficha",
    issuer="Sobreplano",
    status=DocumentStatus.IN_FORCE,
    source_url="https://www.minvivienda.gov.co/0583.pdf",
    reviewed_on=date(2026, 12, 8),
    sources=(FichaSource("Decreto 0583", "https://x.gov.co", date(2026, 12, 8)),),
)
OLD = PassageVersion(
    heading="Artículo 2.1.11.1",
    version=1,
    text="La primera cuota no podrá superar el treinta por ciento de los ingresos.",
    valid_from=date(2021, 3, 9),
    amended_by="Decreto 257 de 2021",
    source_url="https://www.minvivienda.gov.co/257.pdf",
)
NEW = PassageVersion(
    heading="Artículo 2.1.11.1",
    version=2,
    text="La primera cuota no podrá superar el cuarenta por ciento de los ingresos.",
    valid_from=date(2025, 5, 30),
    amended_by="Decreto 0583 de 2025, art. 1",
)
SECTION = PassageVersion(
    heading="Lo que esta ficha no dice",
    version=1,
    text="Pregunte a su caja.",
    valid_from=date(2026, 12, 8),
)
WAGE = MinimumWage(2026, 1_750_905, "Decreto 1469 de 2025", "https://x.gov.co/1469")


class FakeEmbedder:
    def __init__(self) -> None:
        self.calls = 0

    @property
    def model(self) -> str:
        return MODEL

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        self.calls += 1
        return EmbeddingBatch(
            vectors=[[0.001 * (i + 1)] * 1536 for i in range(len(texts))],
            call=LlmCall(MODEL, 10 * len(texts), 0, Decimal("0.0000002"), None),
        )


def ingest(session: Session, *documents: CorpusDocument) -> tuple[int, FakeEmbedder]:
    repository = SqlRegulationCorpusRepository(session)
    plan = plan_ingest(
        documents,
        [WAGE],
        {
            slug: stored
            for slug, stored in repository.stored_documents().items()
            if slug.startswith("test-")
        },
        repository.stored_wages(),
        MODEL,
    )
    embedder = FakeEmbedder()
    RegulationIngester(repository, embedder, SqlLlmUsageRepository(session)).apply(plan)
    return plan.passages_to_embed, embedder


def corpus(document: LegalDocument, *passages: PassageVersion) -> CorpusDocument:
    return CorpusDocument(document, "a" * 64, date(2026, 12, 8), passages)


def embedding_calls(session: Session) -> int:
    return (
        session.scalar(
            select(func.count()).select_from(LlmUsageRow).where(LlmUsageRow.feature == "embedding")
        )
        or 0
    )


def test_the_corpus_round_trips_and_a_second_run_embeds_nothing(session: Session) -> None:
    calls_before = embedding_calls(session)  # the local database may hold the real corpus
    documents = (
        corpus(DOCUMENT, replace(OLD, valid_to=date(2025, 5, 30)), NEW),
        corpus(FICHA, SECTION),
    )
    embedded, embedder = ingest(session, *documents)
    assert embedded == 3 and embedder.calls == 2  # one batch per document

    stored = SqlRegulationCorpusRepository(session).stored_documents()
    assert stored[DOCUMENT.slug].document == DOCUMENT
    assert stored[FICHA.slug].document.sources == FICHA.sources
    old = stored[DOCUMENT.slug].passages[("Artículo 2.1.11.1", 1, 1)].passage
    assert (old.valid_to, old.source_url) == (date(2025, 5, 30), OLD.source_url)
    assert SqlRegulationCorpusRepository(session).stored_wages()[2026] == WAGE
    assert embedding_calls(session) - calls_before == 2

    embedded, embedder = ingest(session, *documents)
    assert (embedded, embedder.calls) == (0, 0)


def test_new_dates_keep_the_stored_vector(session: Session) -> None:
    ingest(session, corpus(DOCUMENT, OLD))
    vector = session.scalar(
        select(LegalPassageRow.embedding).where(LegalPassageRow.heading == OLD.heading)
    )
    embedded, _ = ingest(session, corpus(DOCUMENT, replace(OLD, valid_to=date(2025, 5, 30)), NEW))
    assert embedded == 1  # only the new version
    rows = session.execute(
        select(LegalPassageRow.version, LegalPassageRow.valid_to, LegalPassageRow.embedding)
        .where(LegalPassageRow.heading == OLD.heading)
        .order_by(LegalPassageRow.version)
    ).all()
    assert rows[0].valid_to == date(2025, 5, 30)
    assert vector is not None
    assert list(rows[0].embedding) == pytest.approx(list(vector))


def test_removed_passages_and_documents_are_deleted(session: Session) -> None:
    ingest(session, corpus(DOCUMENT, OLD, NEW), corpus(FICHA, SECTION))
    ingest(session, corpus(DOCUMENT, NEW))
    stored = {
        slug: doc
        for slug, doc in SqlRegulationCorpusRepository(session).stored_documents().items()
        if slug.startswith("test-")
    }
    assert set(stored) == {DOCUMENT.slug}
    assert set(stored[DOCUMENT.slug].passages) == {("Artículo 2.1.11.1", 2, 1)}


def test_a_passage_without_a_vector_must_already_exist(session: Session) -> None:
    repository = SqlRegulationCorpusRepository(session)
    repository.save_document(DOCUMENT, None, None)
    with pytest.raises(ValueError, match="needs a vector"):
        repository.save_passage(DOCUMENT.slug, OLD, "b" * 64, None, MODEL)


def test_the_full_text_column_matches_without_accents(session: Session) -> None:
    ingest(session, corpus(DOCUMENT, NEW))
    found = session.scalar(
        select(func.count())
        .select_from(LegalPassageRow)
        .join(LegalDocumentRow, LegalDocumentRow.id == LegalPassageRow.document_id)
        .where(
            LegalDocumentRow.slug == DOCUMENT.slug,
            LegalPassageRow.tsv.op("@@")(
                func.websearch_to_tsquery(
                    "spanish", func.extensions.immutable_unaccent("cuota cuarenta ingresos")
                )
            ),
        )
    )
    assert found == 1
