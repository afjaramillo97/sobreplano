"""Read the regulations corpus from the repo: manifest, reviewed transcriptions and fichas.

The text of every official passage version is a transcription in corpus/texts/, reviewed by
hand against its source (SPEC 15a); the ingestion checks its words against that source. Fichas
are Markdown with YAML front matter, split into one passage per "## " section.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from sobreplano.domain.errors import DomainValidationError, SourceCheckError
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    FichaSource,
    LegalDocument,
    MinimumWage,
    PassageVersion,
    validate_passage,
)
from sobreplano.domain.subsidy import IncomeBracket, SubsidyBracket
from sobreplano.infrastructure.regulations.source_text import SourceFormat

MANIFEST = "manifest.yaml"
TEXTS = "texts"
FICHA_ISSUER = "Sobreplano"
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
_SECTION = re.compile(r"^## +(.+)$", re.MULTILINE)
_TITLE = re.compile(r"^# +.+$", re.MULTILINE)
_NOT_SLUG = re.compile(r"[^a-z0-9]+")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class VersionEntry(_Strict):
    """One version of a passage in the manifest."""

    version: int
    valid_from: date
    valid_to: date | None = None
    amended_by: str | None = None
    source_url: str | None = None  # the amending norm; defaults to the document's source
    format: Literal["pdf", "html", "doc"] | None = None


class PassageEntry(_Strict):
    """An article or section of an official document, with its versions."""

    heading: str
    versions: list[VersionEntry]


class DocumentEntry(_Strict):
    """A document of the manifest: an official norm with passages, or a ficha with a path."""

    slug: str
    kind: DocumentKind
    path: str | None = None  # fichas only
    title: str | None = None
    number: str | None = None
    issuer: str | None = None
    issued_on: date | None = None
    status: DocumentStatus | None = None
    source_url: str | None = None
    format: Literal["pdf", "html", "doc"] | None = None
    review_by: date | None = None
    passages: list[PassageEntry] = []


class WageEntry(_Strict):
    """A minimum wage row of the manifest."""

    year: int
    amount_cop: int
    decree: str
    source_url: str


class BracketEntry(_Strict):
    """A row of the cajas' subsidy table for new housing, in SMMLV, and the passage behind it."""

    housing: Literal["new"]
    bracket: IncomeBracket
    min_income_smmlv: Decimal
    max_income_smmlv: Decimal
    max_subsidy_smmlv: Decimal
    max_price_share_pct: Decimal
    document: str
    heading: str
    valid_from: date
    valid_to: date | None = None


class Manifest(_Strict):
    """corpus/manifest.yaml."""

    consulted_on: date
    minimum_wages: list[WageEntry]
    subsidy_brackets: list[BracketEntry] = []
    documents: list[DocumentEntry]


class SourceEntry(_Strict):
    """A page a ficha cites."""

    title: str
    url: str
    consulted_on: date


class FichaFrontMatter(_Strict):
    """Front matter of a ficha."""

    slug: str
    kind: DocumentKind
    title: str
    status: DocumentStatus
    reviewed_on: date
    review_by: date | None = None
    issuer: str = FICHA_ISSUER
    issued_on: date | None = None
    sources: list[SourceEntry]


@dataclass(frozen=True)
class SourceCheck:
    """An official source a passage version must be checked against."""

    url: str
    format: SourceFormat


@dataclass(frozen=True)
class LoadedVersion:
    """A whole passage version (not split yet) and the source its words must appear in."""

    passage: PassageVersion
    check: SourceCheck | None  # None for fichas, our own text


@dataclass(frozen=True)
class LoadedDocument:
    """A document of the corpus with its whole versions."""

    document: LegalDocument
    source: SourceCheck | None  # what --check fingerprints; None for fichas
    versions: tuple[LoadedVersion, ...]


@dataclass(frozen=True)
class LoadedCorpus:
    """Everything the manifest asks for."""

    documents: tuple[LoadedDocument, ...]
    wages: tuple[MinimumWage, ...]
    brackets: tuple[SubsidyBracket, ...] = ()


def load_corpus(root: Path) -> LoadedCorpus:
    """Read manifest.yaml, the transcriptions and the fichas under root.

    Raises:
        SourceCheckError: if the manifest or a ficha is malformed, a transcription is missing,
            two documents share a slug, a text fails validate_passage, or a minimum wage or a
            subsidy bracket breaks its rules.
    """
    manifest = _read_manifest(root / MANIFEST)
    documents: list[LoadedDocument] = []
    for entry in manifest.documents:
        if entry.kind is DocumentKind.FICHA or entry.path is not None:
            documents.append(_load_ficha(root, entry))
        else:
            documents.append(_load_official(root, entry, manifest.consulted_on))
    slugs = [loaded.document.slug for loaded in documents]
    duplicates = sorted({slug for slug in slugs if slugs.count(slug) > 1})
    if duplicates:
        raise SourceCheckError(f"duplicate document slugs: {', '.join(duplicates)}")
    try:
        wages = tuple(
            MinimumWage(
                year=wage.year,
                amount_cop=wage.amount_cop,
                decree=wage.decree,
                source_url=wage.source_url,
            )
            for wage in manifest.minimum_wages
        )
    except DomainValidationError as error:
        raise SourceCheckError(f"minimum wage: {error}") from error
    try:
        brackets = tuple(
            SubsidyBracket(
                bracket=entry.bracket,
                min_income_smmlv=entry.min_income_smmlv,
                max_income_smmlv=entry.max_income_smmlv,
                max_subsidy_smmlv=entry.max_subsidy_smmlv,
                max_price_share_pct=entry.max_price_share_pct,
                document_slug=entry.document,
                heading=entry.heading,
                valid_from=entry.valid_from,
                valid_to=entry.valid_to,
            )
            for entry in manifest.subsidy_brackets
        )
    except DomainValidationError as error:
        raise SourceCheckError(f"subsidy bracket: {error}") from error
    return LoadedCorpus(documents=tuple(documents), wages=wages, brackets=brackets)


def heading_slug(heading: str) -> str:
    """File-name form of a heading: "Artículo 2.1.9.1" -> "articulo-2-1-9-1"."""
    decomposed = unicodedata.normalize("NFKD", heading.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _NOT_SLUG.sub("-", plain).strip("-")


def transcription_path(root: Path, document_slug: str, heading: str, version: int) -> Path:
    """Where the reviewed transcription of one passage version lives."""
    return root / TEXTS / document_slug / f"{heading_slug(heading)}.v{version}.txt"


def _read_manifest(path: Path) -> Manifest:
    try:
        return Manifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise SourceCheckError(f"{path}: {error}") from error


def _load_official(root: Path, entry: DocumentEntry, consulted_on: date) -> LoadedDocument:
    required = (entry.title, entry.issuer, entry.status, entry.source_url, entry.format)
    if any(value is None for value in required) or not entry.passages:
        raise SourceCheckError(
            f"{entry.slug}: an official document needs title, issuer, status, source_url, "
            "format and passages"
        )
    document = _checked(
        entry.slug,
        lambda: LegalDocument(
            slug=entry.slug,
            kind=entry.kind,
            title=entry.title or "",
            issuer=entry.issuer or "",
            status=entry.status or DocumentStatus.IN_FORCE,
            source_url=entry.source_url or "",
            reviewed_on=consulted_on,
            number=entry.number,
            issued_on=entry.issued_on,
            review_by=entry.review_by,
        ),
    )
    document_check = SourceCheck(url=document.source_url, format=SourceFormat(entry.format))
    versions: list[LoadedVersion] = []
    for passage in entry.passages:
        for version in passage.versions:
            path = transcription_path(root, entry.slug, passage.heading, version.version)
            text = _read_text(path, entry.slug)
            check = document_check
            if version.source_url is not None:
                check = SourceCheck(
                    url=version.source_url, format=SourceFormat(version.format or entry.format)
                )
            versions.append(
                LoadedVersion(
                    passage=_passage(
                        entry.slug,
                        heading=passage.heading,
                        version=version.version,
                        text=text,
                        valid_from=version.valid_from,
                        valid_to=version.valid_to,
                        amended_by=version.amended_by,
                        source_url=version.source_url,
                    ),
                    check=check,
                )
            )
    return LoadedDocument(document=document, source=document_check, versions=tuple(versions))


def _load_ficha(root: Path, entry: DocumentEntry) -> LoadedDocument:
    if entry.path is None:
        raise SourceCheckError(f"{entry.slug}: a ficha needs a path")
    path = root.parent / entry.path
    match = _FRONT_MATTER.match(_read_text(path, entry.slug))
    if match is None:
        raise SourceCheckError(f"{path}: missing YAML front matter")
    try:
        front = FichaFrontMatter.model_validate(yaml.safe_load(match.group(1)))
    except (yaml.YAMLError, ValidationError) as error:
        raise SourceCheckError(f"{path}: {error}") from error
    if front.slug != entry.slug or front.kind is not entry.kind:
        raise SourceCheckError(f"{path}: slug or kind differ from the manifest")
    if not front.sources:
        raise SourceCheckError(f"{path}: a ficha cites at least one source")
    document = _checked(
        front.slug,
        lambda: LegalDocument(
            slug=front.slug,
            kind=front.kind,
            title=front.title,
            issuer=front.issuer,
            status=front.status,
            # A ficha links to the norm it rests on: its first source.
            source_url=front.sources[0].url,
            reviewed_on=front.reviewed_on,
            issued_on=front.issued_on,
            review_by=front.review_by,
            sources=tuple(
                FichaSource(title=source.title, url=source.url, consulted_on=source.consulted_on)
                for source in front.sources
            ),
        ),
    )
    versions = tuple(
        LoadedVersion(
            passage=_passage(
                front.slug,
                heading=heading,
                version=1,
                text=text,
                valid_from=front.reviewed_on,
            ),
            check=None,
        )
        for heading, text in _sections(front.title, match.group(2))
    )
    if not versions:
        raise SourceCheckError(f"{path}: a ficha needs at least one section")
    return LoadedDocument(document=document, source=None, versions=versions)


def _sections(title: str, body: str) -> list[tuple[str, str]]:
    """The ficha's "## " sections as (heading, text); text before the first one is titled."""
    body = _TITLE.sub("", body, count=1)
    matches = list(_SECTION.finditer(body))
    sections: list[tuple[str, str]] = []
    intro = body[: matches[0].start()] if matches else body
    if intro.strip():
        sections.append((title, intro.strip()))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        text = body[match.end() : end].strip()
        if text:
            sections.append((match.group(1).strip(), text))
    return sections


def _read_text(path: Path, slug: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise SourceCheckError(f"{slug}: cannot read {path}: {error}") from error


def _checked[T](slug: str, build: Callable[[], T]) -> T:
    """Build a domain value, turning its validation error into a corpus error."""
    try:
        return build()
    except DomainValidationError as error:
        raise SourceCheckError(f"{slug}: {error}") from error


def _passage(
    slug: str,
    *,
    heading: str,
    version: int,
    text: str,
    valid_from: date,
    valid_to: date | None = None,
    amended_by: str | None = None,
    source_url: str | None = None,
) -> PassageVersion:
    valid = validate_passage(text)
    if valid is None:
        raise SourceCheckError(
            f"{slug}, {heading} v{version}: the text fails validate_passage "
            "(markup, a URL or e-mail, an instruction to a model, or too long)"
        )
    return _checked(
        f"{slug}, {heading} v{version}",
        lambda: PassageVersion(
            heading=heading,
            version=version,
            text=valid,
            valid_from=valid_from,
            valid_to=valid_to,
            amended_by=amended_by,
            source_url=source_url,
        ),
    )
