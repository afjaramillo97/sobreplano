"""SQL implementation of RegulationSearch: pgvector, Spanish full text and reciprocal rank fusion.

Exact cosine search, without a vector index: at about 1,000 passages a scan is fast and keeps
every match (SPEC 15a). The full-text query ORs the question's lexemes, so a passage needs
some of its words, not all of them; ts_rank prefers the passages with more.
"""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Float,
    Select,
    Text,
    and_,
    cast,
    func,
    literal_column,
    or_,
    select,
    union_all,
)
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from sobreplano.domain.errors import RegulationSearchError
from sobreplano.domain.regulations import (
    NOT_YET_LAW,
    DocumentKind,
    DocumentStatus,
    FichaSource,
    LegalDocument,
    MinimumWage,
    PassageValidity,
    PassageVersion,
    RetrievedPassage,
    SearchMode,
)
from sobreplano.domain.subsidy import SubsidyBracket
from sobreplano.infrastructure.db.models import (
    LegalDocumentRow,
    LegalPassageRow,
    MinimumWageRow,
    SubsidyBracketRow,
)
from sobreplano.infrastructure.db.regulation_repository import NEW_HOUSING, to_bracket

_FICHAS = (DocumentKind.FICHA, DocumentKind.ANNOUNCEMENT)
CANDIDATES_PER_RANKING = 20  # best passages each ranking contributes to the fusion
RRF_K = 60  # reciprocal rank fusion constant


class SqlRegulationSearch:
    """Searches the corpus tables in one session."""

    def __init__(self, session: Session) -> None:
        self._session = session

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
        """Passages in force on as_of, best first; see RegulationSearch.

        Raises:
            RegulationSearchError: if any passage was embedded with another model, or a
                vector mode gets no query vector.
        """
        self._ensure_one_model(embedding_model)
        if mode is SearchMode.CONTEXT:
            return self._fichas(as_of)
        if query_vector is None:
            raise RegulationSearchError(f"{mode} search needs a query vector")
        distance = LegalPassageRow.embedding.cosine_distance(query_vector)
        vector_rank = _ranked(distance.asc(), as_of)
        rankings: list[Select[UUID, Any]] = [vector_rank]
        if mode is SearchMode.HYBRID:
            tsquery = _any_word_query(query)
            text_rank = _ranked(func.ts_rank(LegalPassageRow.tsv, tsquery).desc(), as_of).where(
                LegalPassageRow.tsv.op("@@")(tsquery)
            )
            rankings.append(text_rank)
        candidates = union_all(*rankings).subquery()
        fused = (
            select(
                candidates.c.id,
                func.sum(cast(1.0, Float) / (RRF_K + candidates.c.rank)).label("score"),
            )
            .group_by(candidates.c.id)
            .subquery()
        )
        rows = self._session.execute(
            select(LegalPassageRow, LegalDocumentRow, fused.c.score)
            .join(fused, fused.c.id == LegalPassageRow.id)
            .join(LegalDocumentRow, LegalDocumentRow.id == LegalPassageRow.document_id)
            .order_by(fused.c.score.desc(), LegalPassageRow.heading, LegalPassageRow.part)
            .limit(limit)
        ).all()
        return [
            RetrievedPassage(_document(document), _passage(passage), float(score))
            for passage, document, score in rows
        ]

    def _fichas(self, as_of: date) -> list[RetrievedPassage]:
        rows = self._session.execute(
            select(LegalPassageRow, LegalDocumentRow)
            .join(LegalDocumentRow, LegalDocumentRow.id == LegalPassageRow.document_id)
            .where(LegalDocumentRow.kind.in_(_FICHAS), _in_force(as_of))
            .order_by(LegalDocumentRow.slug, LegalPassageRow.heading, LegalPassageRow.part)
        ).all()
        return [
            RetrievedPassage(_document(document), _passage(passage), 1.0)
            for passage, document in rows
        ]

    def _ensure_one_model(self, embedding_model: str) -> None:
        others = self._session.scalars(
            select(LegalPassageRow.embedding_model)
            .where(LegalPassageRow.embedding_model != embedding_model)
            .distinct()
        ).all()
        if others:
            raise RegulationSearchError(
                f"the corpus holds vectors of {', '.join(sorted(others))}; queries use "
                f"{embedding_model}: run ingest_regulations --apply"
            )


class SqlRegulationCatalog:
    """Lists the corpus documents and reads the minimum wages and subsidy brackets."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_documents(self) -> list[LegalDocument]:
        """Every document, newest first; fichas and documents without a date last."""
        rows = self._session.scalars(
            select(LegalDocumentRow).order_by(
                LegalDocumentRow.issued_on.desc().nulls_last(), LegalDocumentRow.title
            )
        ).all()
        return [_document(row) for row in rows]

    def get_wage(self, year: int) -> MinimumWage | None:
        """The minimum wage of year, or None if it was not loaded."""
        row = self._session.get(MinimumWageRow, year)
        if row is None:
            return None
        return MinimumWage(
            year=row.year, amount_cop=row.amount_cop, decree=row.decree, source_url=row.source_url
        )

    def get_document(self, slug: str) -> LegalDocument | None:
        """One corpus document by slug, without its text, or None."""
        row = self._session.scalars(
            select(LegalDocumentRow).where(LegalDocumentRow.slug == slug)
        ).first()
        return None if row is None else _document(row)

    def list_validity(self) -> dict[str, list[PassageValidity]]:
        """Every article version without its text, by document slug: heading, version, dates
        and origin. Read from part 1, which every version has."""
        rows = self._session.execute(
            select(
                LegalDocumentRow.slug,
                LegalPassageRow.heading,
                LegalPassageRow.version,
                LegalPassageRow.valid_from,
                LegalPassageRow.valid_to,
                LegalPassageRow.amended_by,
                LegalPassageRow.source_url,
            )
            .join(LegalDocumentRow, LegalPassageRow.document_id == LegalDocumentRow.id)
            .where(LegalPassageRow.part == 1)
            .order_by(LegalDocumentRow.slug, LegalPassageRow.heading, LegalPassageRow.version)
        ).all()
        validity: dict[str, list[PassageValidity]] = {}
        for row in rows:
            validity.setdefault(row.slug, []).append(
                PassageValidity(
                    heading=row.heading,
                    version=row.version,
                    valid_from=row.valid_from,
                    valid_to=row.valid_to,
                    amended_by=row.amended_by,
                    source_url=row.source_url,
                )
            )
        return validity

    def list_wages(self) -> list[MinimumWage]:
        """Every loaded minimum wage, oldest year first."""
        rows = self._session.scalars(select(MinimumWageRow).order_by(MinimumWageRow.year)).all()
        return [
            MinimumWage(
                year=row.year,
                amount_cop=row.amount_cop,
                decree=row.decree,
                source_url=row.source_url,
            )
            for row in rows
        ]

    def brackets_on(self, day: date) -> list[SubsidyBracket]:
        """The new-housing subsidy brackets in force on day, lowest income first."""
        rows = self._session.scalars(
            select(SubsidyBracketRow)
            .where(
                SubsidyBracketRow.housing == NEW_HOUSING,
                SubsidyBracketRow.valid_from <= day,
                or_(SubsidyBracketRow.valid_to.is_(None), SubsidyBracketRow.valid_to > day),
            )
            .order_by(SubsidyBracketRow.min_income_smmlv)
        ).all()
        return [to_bracket(row) for row in rows]


def _in_force(as_of: date) -> ColumnElement[bool]:
    """Same rule as domain.regulations.is_in_force, in SQL."""
    open_ended = LegalPassageRow.valid_to.is_(None)
    return or_(
        LegalDocumentRow.status.in_(NOT_YET_LAW),
        and_(
            LegalPassageRow.valid_from <= as_of,
            or_(open_ended, LegalPassageRow.valid_to > as_of),
            ~and_(LegalDocumentRow.status == DocumentStatus.REPEALED, open_ended),
        ),
    )


def _ranked(order: ColumnElement[Any], as_of: date) -> Select[UUID, Any]:
    """The first CANDIDATES_PER_RANKING passages in force, with their 1-based rank."""
    return (
        select(LegalPassageRow.id, func.row_number().over(order_by=order).label("rank"))
        .join(LegalDocumentRow, LegalDocumentRow.id == LegalPassageRow.document_id)
        .where(_in_force(as_of))
        .order_by(order)
        .limit(CANDIDATES_PER_RANKING)
    )


def _any_word_query(query: str) -> ColumnElement[Any]:
    """A tsquery matching any lexeme of the question, without accents, as the column does."""
    every_word = func.plainto_tsquery(
        literal_column("'spanish'::regconfig"), func.extensions.immutable_unaccent(query)
    )
    return cast(func.replace(cast(every_word, Text), "&", "|"), TSQUERY)


def _document(row: LegalDocumentRow) -> LegalDocument:
    return LegalDocument(
        slug=row.slug,
        kind=row.kind,
        title=row.title,
        issuer=row.issuer,
        status=row.status,
        source_url=row.source_url,
        reviewed_on=row.reviewed_on,
        number=row.number,
        issued_on=row.issued_on,
        review_by=row.review_by,
        sources=tuple(
            FichaSource(s["title"], s["url"], date.fromisoformat(s["consulted_on"]))
            for s in row.sources
        ),
    )


def _passage(row: LegalPassageRow) -> PassageVersion:
    return PassageVersion(
        heading=row.heading,
        version=row.version,
        part=row.part,
        text=row.text,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        amended_by=row.amended_by,
        source_url=row.source_url,
    )
