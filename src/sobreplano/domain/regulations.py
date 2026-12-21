"""Regulations corpus: documents, versions of their articles, and which version rules on a date.

Norms change one article at a time, so validity lives on each passage version, not on the
document. Drafts and announcements are not law: they are always shown, labelled with their status.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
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

MAX_PASSAGE_TOKENS = 400  # longer articles are split by paragraphs (SPEC 15a)
MAX_PASSAGE_LENGTH = 20_000  # characters of one version, before splitting
MIN_WORDS_FOUND = 0.9  # share of a transcription's words its official source must contain
_CHARS_PER_TOKEN = 4  # rough Spanish average for OpenAI tokenizers; only sizes the chunks

# Passages reach the advisor, so text that addresses a model is refused (SPEC 10). Legal text
# says "sistema" and "instrucciones" on its own, so whole phrases are matched, not words.
_PASSAGE_FORBIDDEN_CHARS = frozenset("<>{}`")
_PASSAGE_URL_OR_EMAIL = re.compile(r"https?://|www\.|\S@\S", re.IGNORECASE)
_PASSAGE_INJECTION = re.compile(
    r"\b(ignora|ignore|olvida|forget|disregard)\b.{0,40}\b(instruc|indicacion|regla|rule|prompt)"
    r"|\bsystem\s*prompt|\bprompt\s+del\s+sistema|\beres\s+un\s+(asistente|modelo)"
    r"|\byou\s+are\s+(an?\s+)?(assistant|ai|model)\b"
    r"|^\s*(system|assistant|user|sistema|asistente|usuario)\s*:",
    re.MULTILINE,
)
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_END = re.compile(r"(?<=[.;:])\s+")
_WORD = re.compile(r"[a-z0-9]+")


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

    A long version is stored in parts (1, 2, ...) that share heading, version and dates.
    source_url names the amending norm the text came from, when it is not the document.

    Raises:
        DomainValidationError: if the heading or text is empty, the version or part is below
            1, valid_to is not after valid_from, or source_url is not https.
    """

    heading: str
    version: int
    text: str
    valid_from: date
    valid_to: date | None = None
    amended_by: str | None = None
    source_url: str | None = None
    part: int = 1

    def __post_init__(self) -> None:
        if not self.heading.strip() or not self.text.strip():
            raise DomainValidationError("a passage needs a heading and a text")
        if self.version < 1 or self.part < 1:
            raise DomainValidationError(
                f"version and part must be >= 1, got {self.version} and {self.part}"
            )
        if self.source_url is not None and not self.source_url.startswith("https://"):
            raise DomainValidationError(f"source_url must be https, got {self.source_url!r}")
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise DomainValidationError(
                f"valid_to ({self.valid_to}) must be after valid_from ({self.valid_from})"
            )


@dataclass(frozen=True)
class PassageValidity:
    """When a version of an article rules and where it comes from, without its text: what
    /normas/ shows of each article the advisor uses (SPEC 15c)."""

    heading: str
    version: int
    valid_from: date
    valid_to: date | None = None
    amended_by: str | None = None
    source_url: str | None = None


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


@dataclass(frozen=True)
class MinimumWage:
    """The SMMLV of a year and the decree that set it.

    Raises:
        DomainValidationError: if the year is outside 2000-2100, the amount is not > 0 or
            the source URL is not https.
    """

    year: int
    amount_cop: int
    decree: str
    source_url: str

    def __post_init__(self) -> None:
        if not 2000 <= self.year <= 2100:
            raise DomainValidationError(f"year must be between 2000 and 2100, got {self.year}")
        if self.amount_cop <= 0:
            raise DomainValidationError(f"amount_cop must be > 0, got {self.amount_cop}")
        if not self.source_url.startswith("https://"):
            raise DomainValidationError(f"source_url must be https, got {self.source_url!r}")


def validate_passage(text: str, max_length: int = MAX_PASSAGE_LENGTH) -> str | None:
    """The text without surrounding spaces if it may enter the corpus, else None.

    The SPEC 10 rules adapted to long legal text: line breaks are allowed and injection is
    matched by phrase ("ignora las instrucciones", "system prompt", "eres un asistente", a
    line opening with "SYSTEM:"), because norms use "sistema" and "instrucciones" plainly.
    None when the text is empty, longer than max_length, has one of < > { } `, a URL or an
    email, or such a phrase (compared without accents or case).
    """
    stripped = text.strip()
    if not stripped or len(stripped) > max_length:
        return None
    if any(char in _PASSAGE_FORBIDDEN_CHARS for char in stripped):
        return None
    if _PASSAGE_URL_OR_EMAIL.search(stripped) or _PASSAGE_INJECTION.search(_plain(stripped)):
        return None
    return stripped


def estimate_tokens(text: str) -> int:
    """Rough token count of a text, enough to size passages; never below 1."""
    return max(1, len(text) // _CHARS_PER_TOKEN)


def split_passage(text: str, max_tokens: int = MAX_PASSAGE_TOKENS) -> list[str]:
    """The text in parts of about max_tokens, cut between paragraphs.

    A paragraph longer than max_tokens is cut between sentences. Every part after the first
    opens with the last sentence of the part before, so a rule split across parts keeps its
    context. A text that fits is returned whole.
    """
    if estimate_tokens(text) <= max_tokens:
        return [text.strip()]
    pieces: list[str] = []
    for paragraph in _PARAGRAPH_BREAK.split(text.strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if estimate_tokens(paragraph) <= max_tokens:
            pieces.append(paragraph)
        else:
            pieces.extend(_SENTENCE_END.split(paragraph))
    parts: list[str] = []
    current: list[str] = []
    for piece in pieces:
        candidate = "\n\n".join([*current, piece])
        if current and estimate_tokens(candidate) > max_tokens:
            parts.append("\n\n".join(current))
            current = [_last_sentence(current[-1]), piece]
        else:
            current.append(piece)
    parts.append("\n\n".join(current))
    return parts


def words_found_ratio(transcription: str, source_text: str) -> float:
    """Share of the transcription's distinct words that the source text also has.

    Words are compared without accents or case, and only from three letters up, so OCR noise
    in short tokens does not decide. 1.0 for a transcription without such words.
    """
    wanted = {word for word in _WORD.findall(_plain(transcription)) if len(word) >= 3}
    if not wanted:
        return 1.0
    available = set(_WORD.findall(_plain(source_text)))
    return len(wanted & available) / len(wanted)


def _plain(text: str) -> str:
    """Casefolded text without accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _last_sentence(text: str) -> str:
    return _SENTENCE_END.split(text.strip())[-1]


type PassageKey = tuple[str, int, int]  # heading, version, part


@dataclass(frozen=True)
class StoredPassage:
    """What the corpus table holds for one passage part, enough to tell whether it changed."""

    passage: PassageVersion
    text_sha256: str  # of embedding_input(): a changed title or heading also re-embeds
    embedding_model: str


@dataclass(frozen=True)
class StoredDocument:
    """A document as stored, with its passages by key."""

    document: LegalDocument
    source_sha256: str | None
    passages: dict[PassageKey, StoredPassage]


@dataclass(frozen=True)
class CorpusDocument:
    """A document as the manifest wants it: metadata, source hash and passages split in parts."""

    document: LegalDocument
    source_sha256: str | None
    retrieved_on: date | None
    passages: tuple[PassageVersion, ...]


def passage_key(passage: PassageVersion) -> PassageKey:
    """The identity of a passage part inside its document."""
    return (passage.heading, passage.version, passage.part)


def embedding_input(document: LegalDocument, passage: PassageVersion) -> str:
    """The text that is embedded for a passage: document title and heading give it context."""
    return f"{document.title}. {passage.heading}\n\n{passage.text}"


class SearchMode(StrEnum):
    """How the corpus is searched; the three variants SPEC 15a compares."""

    CONTEXT = "context"  # every ficha in force, whatever the question
    VECTOR = "vector"
    HYBRID = "hybrid"  # vectors and full text, fused by reciprocal rank


@dataclass(frozen=True)
class RetrievedPassage:
    """A passage found for a question, with its document and its fused score."""

    document: LegalDocument
    passage: PassageVersion
    score: float


def passage_parts(passages: Iterable[PassageVersion]) -> list[PassageVersion]:
    """Whole versions split into parts of about MAX_PASSAGE_TOKENS (see split_passage)."""
    return [
        replace(passage, part=index, text=text)
        for passage in passages
        for index, text in enumerate(split_passage(passage.text), start=1)
    ]
