"""SQLAlchemy implementation of RegulationCorpusRepository."""

from datetime import date
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.regulations import (
    FichaSource,
    LegalDocument,
    MinimumWage,
    PassageKey,
    PassageVersion,
    StoredDocument,
    StoredPassage,
)
from sobreplano.domain.subsidy import BracketKey, SubsidyBracket, bracket_key
from sobreplano.infrastructure.db.models import (
    LegalDocumentRow,
    LegalPassageRow,
    MinimumWageRow,
    SubsidyBracketRow,
)

NEW_HOUSING = "new"  # the only housing kind with a caja table in the corpus (SPEC 15b)


class SqlRegulationCorpusRepository:
    """Reads and writes the corpus tables. Flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def stored_documents(self) -> dict[str, StoredDocument]:
        """Every stored document with its passages, by slug. Vectors are not loaded."""
        documents = self._session.scalars(select(LegalDocumentRow)).all()
        passages = self._session.execute(
            select(
                LegalPassageRow.document_id,
                LegalPassageRow.heading,
                LegalPassageRow.version,
                LegalPassageRow.part,
                LegalPassageRow.text,
                LegalPassageRow.valid_from,
                LegalPassageRow.valid_to,
                LegalPassageRow.amended_by,
                LegalPassageRow.source_url,
                LegalPassageRow.text_sha256,
                LegalPassageRow.embedding_model,
            )
        ).all()
        by_document: dict[UUID, dict[PassageKey, StoredPassage]] = {}
        for row in passages:
            passage = PassageVersion(
                heading=row.heading,
                version=row.version,
                part=row.part,
                text=row.text,
                valid_from=row.valid_from,
                valid_to=row.valid_to,
                amended_by=row.amended_by,
                source_url=row.source_url,
            )
            by_document.setdefault(row.document_id, {})[(row.heading, row.version, row.part)] = (
                StoredPassage(
                    passage=passage,
                    text_sha256=row.text_sha256,
                    embedding_model=row.embedding_model,
                )
            )
        return {
            row.slug: StoredDocument(
                document=_document(row),
                source_sha256=row.source_sha256,
                passages=by_document.get(row.id, {}),
            )
            for row in documents
        }

    def stored_wages(self) -> dict[int, MinimumWage]:
        """Every stored minimum wage, by year."""
        return {
            row.year: MinimumWage(
                year=row.year,
                amount_cop=row.amount_cop,
                decree=row.decree,
                source_url=row.source_url,
            )
            for row in self._session.scalars(select(MinimumWageRow))
        }

    def save_document(
        self, document: LegalDocument, source_sha256: str | None, retrieved_on: date | None
    ) -> None:
        """Insert the document or update it by slug."""
        values: dict[str, Any] = {
            "kind": document.kind,
            "title": document.title,
            "number": document.number,
            "issuer": document.issuer,
            "issued_on": document.issued_on,
            "status": document.status,
            "source_url": document.source_url,
            "source_sha256": source_sha256,
            "retrieved_on": retrieved_on,
            "reviewed_on": document.reviewed_on,
            "review_by": document.review_by,
            "sources": [
                {
                    "title": source.title,
                    "url": source.url,
                    "consulted_on": source.consulted_on.isoformat(),
                }
                for source in document.sources
            ],
        }
        statement = insert(LegalDocumentRow).values(id=uuid4(), slug=document.slug, **values)
        self._session.execute(statement.on_conflict_do_update(index_elements=["slug"], set_=values))
        self._session.flush()

    def delete_document(self, slug: str) -> None:
        """Delete a document; its passages go with it (ON DELETE CASCADE)."""
        self._session.execute(delete(LegalDocumentRow).where(LegalDocumentRow.slug == slug))
        self._session.flush()

    def save_passage(
        self,
        document_slug: str,
        passage: PassageVersion,
        text_sha256: str,
        embedding: list[float] | None,
        embedding_model: str,
    ) -> None:
        """Insert or update one passage part; None as embedding keeps the stored vector.

        Raises:
            ValueError: if a new passage comes without a vector, or the document is unknown.
        """
        document_id = self._session.scalar(
            select(LegalDocumentRow.id).where(LegalDocumentRow.slug == document_slug)
        )
        if document_id is None:
            raise ValueError(f"unknown document {document_slug!r}: save it first")
        values: dict[str, Any] = {
            "text": passage.text,
            "valid_from": passage.valid_from,
            "valid_to": passage.valid_to,
            "amended_by": passage.amended_by,
            "source_url": passage.source_url,
            "text_sha256": text_sha256,
            "embedding_model": embedding_model,
        }
        key = {
            "document_id": document_id,
            "heading": passage.heading,
            "version": passage.version,
            "part": passage.part,
        }
        if embedding is None:
            updated_id = self._session.scalar(
                update(LegalPassageRow)
                .where(
                    LegalPassageRow.document_id == document_id,
                    LegalPassageRow.heading == passage.heading,
                    LegalPassageRow.version == passage.version,
                    LegalPassageRow.part == passage.part,
                )
                .values(**values)
                .returning(LegalPassageRow.id)
            )
            if updated_id is None:
                raise ValueError(f"{document_slug}: {passage.heading} is new and needs a vector")
        else:
            values["embedding"] = embedding
            statement = insert(LegalPassageRow).values(id=uuid4(), **key, **values)
            self._session.execute(
                statement.on_conflict_do_update(
                    index_elements=["document_id", "heading", "version", "part"], set_=values
                )
            )
        self._session.flush()

    def delete_passage(self, document_slug: str, key: PassageKey) -> None:
        """Delete one passage part."""
        heading, version, part = key
        document_id = select(LegalDocumentRow.id).where(LegalDocumentRow.slug == document_slug)
        self._session.execute(
            delete(LegalPassageRow).where(
                LegalPassageRow.document_id == document_id.scalar_subquery(),
                LegalPassageRow.heading == heading,
                LegalPassageRow.version == version,
                LegalPassageRow.part == part,
            )
        )
        self._session.flush()

    def save_wage(self, wage: MinimumWage) -> None:
        """Insert the minimum wage or update it by year."""
        values: dict[str, Any] = {
            "amount_cop": wage.amount_cop,
            "decree": wage.decree,
            "source_url": wage.source_url,
        }
        statement = insert(MinimumWageRow).values(year=wage.year, **values)
        self._session.execute(statement.on_conflict_do_update(index_elements=["year"], set_=values))
        self._session.flush()

    def stored_brackets(self) -> dict[BracketKey, SubsidyBracket]:
        """Every stored subsidy bracket, by code and start."""
        brackets = (to_bracket(row) for row in self._session.scalars(select(SubsidyBracketRow)))
        return {bracket_key(bracket): bracket for bracket in brackets}

    def save_bracket(self, bracket: SubsidyBracket) -> None:
        """Insert the bracket or update it by (housing, bracket, valid_from)."""
        values: dict[str, Any] = {
            "valid_to": bracket.valid_to,
            "min_income_smmlv": bracket.min_income_smmlv,
            "max_income_smmlv": bracket.max_income_smmlv,
            "max_subsidy_smmlv": bracket.max_subsidy_smmlv,
            "max_price_share_pct": bracket.max_price_share_pct,
            "document_slug": bracket.document_slug,
            "heading": bracket.heading,
        }
        statement = insert(SubsidyBracketRow).values(
            housing=NEW_HOUSING, bracket=bracket.bracket, valid_from=bracket.valid_from, **values
        )
        self._session.execute(
            statement.on_conflict_do_update(
                index_elements=["housing", "bracket", "valid_from"], set_=values
            )
        )
        self._session.flush()

    def delete_bracket(self, key: BracketKey) -> None:
        """Delete one subsidy bracket row."""
        code, valid_from = key
        self._session.execute(
            delete(SubsidyBracketRow).where(
                SubsidyBracketRow.housing == NEW_HOUSING,
                SubsidyBracketRow.bracket == code,
                SubsidyBracketRow.valid_from == valid_from,
            )
        )
        self._session.flush()


def to_bracket(row: SubsidyBracketRow) -> SubsidyBracket:
    """The domain bracket of a row; Numeric(5, 2) comes back as 2.00, equal to 2."""
    return SubsidyBracket(
        bracket=row.bracket,
        min_income_smmlv=row.min_income_smmlv,
        max_income_smmlv=row.max_income_smmlv,
        max_subsidy_smmlv=row.max_subsidy_smmlv,
        max_price_share_pct=row.max_price_share_pct,
        document_slug=row.document_slug,
        heading=row.heading,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
    )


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
            FichaSource(
                title=source["title"],
                url=source["url"],
                consulted_on=date.fromisoformat(source["consulted_on"]),
            )
            for source in row.sources
        ),
    )
