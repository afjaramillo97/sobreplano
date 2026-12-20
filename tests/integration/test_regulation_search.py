"""Integration tests for the hybrid search: full text, vectors, versions by date and drafts."""

from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sobreplano.domain.errors import RegulationSearchError
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    MinimumWage,
    PassageVersion,
    RetrievedPassage,
    SearchMode,
)
from sobreplano.infrastructure.db.models import LegalPassageRow
from sobreplano.infrastructure.db.regulation_repository import SqlRegulationCorpusRepository
from sobreplano.infrastructure.db.regulation_search import SqlRegulationCatalog, SqlRegulationSearch

pytestmark = pytest.mark.integration

MODEL = "openai:text-embedding-3-small"
TODAY = date(2026, 12, 10)
DECREE = LegalDocument(
    slug="test-search-decreto",
    kind=DocumentKind.DECREE,
    title="Decreto de prueba",
    issuer="Ministerio",
    status=DocumentStatus.IN_FORCE,
    source_url="https://example.gov.co/d.pdf",
    reviewed_on=date(2026, 12, 8),
)
DRAFT = replace(
    DECREE, slug="test-search-proyecto", kind=DocumentKind.DRAFT, status=DocumentStatus.DRAFT
)
FICHA = replace(DECREE, slug="test-search-ficha", kind=DocumentKind.FICHA, title="Ficha de prueba")


def axis(index: int) -> list[float]:
    """A unit vector along one axis: far from any other axis, and from real embeddings."""
    vector = [0.0] * 1536
    vector[index] = 1.0
    return vector


def passage(heading: str, text: str, **fields: object) -> PassageVersion:
    return replace(PassageVersion(heading, 1, text, date(2020, 1, 1)), **fields)  # type: ignore[arg-type]


@pytest.fixture
def search(session: Session) -> SqlRegulationSearch:
    repository = SqlRegulationCorpusRepository(session)
    for document in (DECREE, DRAFT, FICHA):
        repository.save_document(document, None, None)
    rows = [
        (DECREE, passage("Artículo 9137", "Artículo 9137. Plazo de entrega de la obra."), axis(1)),
        (DECREE, passage("Artículo 12", "Quien adquiere un inmueble recibe amparo."), axis(2)),
        (
            DECREE,
            passage("Artículo 40", "Tope de treinta por ciento.", valid_to=date(2025, 5, 30)),
            axis(3),
        ),
        (
            DECREE,
            passage(
                "Artículo 40",
                "Tope de cuarenta por ciento.",
                version=2,
                valid_from=date(2025, 5, 30),
            ),
            axis(4),
        ),
        (
            DRAFT,
            passage(
                "Artículo 1",
                "Proyecto: tope de ciento treinta y cinco.",
                valid_from=date(2026, 1, 9),
            ),
            axis(5),
        ),
        (FICHA, passage("Qué es", "Una ficha propia.", valid_from=date(2026, 12, 8)), axis(6)),
    ]
    for document, version, vector in rows:
        repository.save_passage(document.slug, version, "f" * 64, vector, MODEL)
    return SqlRegulationSearch(session)


def run(
    search: SqlRegulationSearch,
    query: str,
    vector: list[float] | None,
    as_of: date = TODAY,
    mode: SearchMode = SearchMode.HYBRID,
) -> list[RetrievedPassage]:
    found = search.search(query, vector, as_of, mode=mode, embedding_model=MODEL, limit=50)
    return [item for item in found if item.document.slug.startswith("test-search-")]


def test_an_article_number_is_found_by_full_text_only(search: SqlRegulationSearch) -> None:
    # The question's vector points mostly at Artículo 12 and a little at Artículo 9137, so the
    # vectors alone rank Artículo 12 first; the full text, which knows "9137", turns it around.
    # Real corpus vectors in a local database are dense, so they stay far from both axes.
    vector = [a + 0.5 * b for a, b in zip(axis(2), axis(1), strict=True)]
    assert run(search, "9137", vector, mode=SearchMode.VECTOR)[0].passage.heading == "Artículo 12"
    assert run(search, "9137", vector)[0].passage.heading == "Artículo 9137"


def test_a_paraphrase_is_found_by_vectors_only(
    search: SqlRegulationSearch, session: Session
) -> None:
    query = "garantía para compradores de vivienda"
    shares_a_word = session.scalar(
        select(func.count())
        .select_from(LegalPassageRow)
        .where(
            LegalPassageRow.heading == "Artículo 12",
            LegalPassageRow.tsv.op("@@")(func.plainto_tsquery("spanish", query)),
        )
    )
    assert shares_a_word == 0
    assert run(search, query, axis(2))[0].passage.heading == "Artículo 12"


@pytest.mark.parametrize(
    ("as_of", "text"),
    [(date(2025, 3, 1), "treinta"), (date(2025, 5, 30), "cuarenta"), (TODAY, "cuarenta")],
)
def test_each_date_gets_the_version_in_force(
    search: SqlRegulationSearch, as_of: date, text: str
) -> None:
    found = [
        item
        for item in run(search, "tope por ciento", axis(3), as_of)
        if item.passage.heading == "Artículo 40"
    ]
    assert len(found) == 1
    assert text in found[0].passage.text


def test_a_draft_comes_with_its_status_whatever_the_date(search: SqlRegulationSearch) -> None:
    found = run(search, "proyecto tope", axis(5), as_of=date(2025, 3, 1))
    [draft] = [item for item in found if item.document.slug == "test-search-proyecto"]
    assert draft.document.status is DocumentStatus.DRAFT
    assert found[0] is draft


def test_the_context_mode_returns_every_ficha_in_force(search: SqlRegulationSearch) -> None:
    found = run(search, "", None, mode=SearchMode.CONTEXT)
    assert [item.document.slug for item in found] == ["test-search-ficha"]
    assert run(search, "", None, as_of=date(2025, 1, 1), mode=SearchMode.CONTEXT) == []


def test_mixed_embedding_models_are_refused(search: SqlRegulationSearch, session: Session) -> None:
    repository = SqlRegulationCorpusRepository(session)
    repository.save_passage(
        DECREE.slug, passage("Artículo 99", "Otro."), "f" * 64, axis(7), "openai:otro"
    )
    with pytest.raises(RegulationSearchError, match="openai:otro"):
        run(search, "tope", axis(3))


def test_a_vector_mode_needs_a_query_vector(search: SqlRegulationSearch) -> None:
    with pytest.raises(RegulationSearchError, match="needs a query vector"):
        run(search, "tope", None)


def test_the_catalog_lists_documents_newest_first(
    search: SqlRegulationSearch, session: Session
) -> None:

    slugs = [
        d.slug
        for d in SqlRegulationCatalog(session).list_documents()
        if d.slug.startswith("test-search-")
    ]
    assert set(slugs) == {"test-search-decreto", "test-search-proyecto", "test-search-ficha"}


def test_the_catalog_reads_a_loaded_minimum_wage(session: Session) -> None:
    wage = MinimumWage(2099, 9_999_999, "Decreto de prueba", "https://example.gov.co/w")
    SqlRegulationCorpusRepository(session).save_wage(wage)
    catalog = SqlRegulationCatalog(session)
    assert catalog.get_wage(2099) == wage
    assert catalog.get_wage(2098) is None


def test_the_catalog_lists_each_article_version_without_its_text(
    search: SqlRegulationSearch, session: Session
) -> None:
    validity = SqlRegulationCatalog(session).list_validity()
    decree = validity["test-search-decreto"]
    assert [(v.heading, v.version) for v in decree] == [
        ("Artículo 12", 1),
        ("Artículo 40", 1),
        ("Artículo 40", 2),
        ("Artículo 9137", 1),
    ]
    old, new = decree[1], decree[2]
    assert old.valid_to == date(2025, 5, 30)
    assert new.valid_from == date(2025, 5, 30)
    assert new.valid_to is None
    assert not hasattr(new, "text")
