"""Regulations corpus: documents, versions of their articles, and which version rules on a date.

Norms change one article at a time, so validity lives on each passage version, not on the
document. Drafts and announcements are not law: they are always shown, labelled with their status.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from sobreplano.domain.errors import DomainValidationError


class DocumentKind(StrEnum):
    """What a corpus document is."""

    LAW = "law"
    DECREE = "decree"
    RESOLUTION = "resolution"
    CIRCULAR = "circular"
    DRAFT = "draft"
    ANNOUNCEMENT = "announcement"
    FICHA = "ficha"


class DocumentStatus(StrEnum):
    """Legal standing of a document as a whole."""

    IN_FORCE = "in_force"
    REPEALED = "repealed"
    DRAFT = "draft"
    ANNOUNCED = "announced"


NOT_YET_LAW = frozenset({DocumentStatus.DRAFT, DocumentStatus.ANNOUNCED})


@dataclass(frozen=True)
class FichaSource:
    """A page a ficha cites, with the day it was read."""

    title: str
    url: str
    consulted_on: date


@dataclass(frozen=True)
class LegalDocument:
    """An official norm or one of our fichas, without its text.

    Raises:
        DomainValidationError: if the slug or title is empty, the source URL is not https,
            or review_by is before reviewed_on.
    """

    slug: str
    kind: DocumentKind
    title: str
    issuer: str
    status: DocumentStatus
    source_url: str
    reviewed_on: date
    number: str | None = None
    issued_on: date | None = None
    review_by: date | None = None
    sources: tuple[FichaSource, ...] = ()

    def __post_init__(self) -> None:
        if not self.slug.strip() or not self.title.strip():
            raise DomainValidationError("a legal document needs a slug and a title")
        if not self.source_url.startswith("https://"):
            raise DomainValidationError(f"source_url must be https, got {self.source_url!r}")
        if self.review_by is not None and self.review_by < self.reviewed_on:
            raise DomainValidationError(
                f"review_by ({self.review_by}) is before reviewed_on ({self.reviewed_on})"
            )


@dataclass(frozen=True)
class PassageVersion:
    """One version of an article or section, in force from valid_from until valid_to (exclusive).

    Raises:
        DomainValidationError: if the heading or text is empty, the version is below 1,
            or valid_to is not after valid_from.
    """

    heading: str
    version: int
    text: str
    valid_from: date
    valid_to: date | None = None
    amended_by: str | None = None

    def __post_init__(self) -> None:
        if not self.heading.strip() or not self.text.strip():
            raise DomainValidationError("a passage needs a heading and a text")
        if self.version < 1:
            raise DomainValidationError(f"version must be >= 1, got {self.version}")
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise DomainValidationError(
                f"valid_to ({self.valid_to}) must be after valid_from ({self.valid_from})"
            )


def is_in_force(passage: PassageVersion, document: LegalDocument, as_of: date) -> bool:
    """Whether a passage version may be quoted as ruling on as_of.

    Drafts and announcements always qualify, so they can be shown as such. A repealed
    document only answers for dates before its passages closed: an open-ended passage of a
    repealed document never qualifies.
    """
    if document.status in NOT_YET_LAW:
        return True
    if document.status is DocumentStatus.REPEALED and passage.valid_to is None:
        return False
    return passage.valid_from <= as_of and (passage.valid_to is None or as_of < passage.valid_to)


def needs_review(document: LegalDocument, today: date) -> bool:
    """Whether a document reached its review date and must be checked against its source."""
    return document.review_by is not None and today >= document.review_by
