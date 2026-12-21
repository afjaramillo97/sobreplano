"""Plain text and fingerprint of an official source, to check a transcription against it."""

import hashlib
import io
import logging
from enum import StrEnum

from bs4 import BeautifulSoup
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from sobreplano.domain.errors import SourceCheckError

# pypdf warns on every damaged object of the scanned decrees; the word check is what matters.
logging.getLogger("pypdf").setLevel(logging.ERROR)


class SourceFormat(StrEnum):
    """How an official source is published."""

    PDF = "pdf"
    HTML = "html"
    DOC = "doc"  # Word 97: hashed only, its text is not extracted


def source_text(content: bytes, source_format: SourceFormat) -> str | None:
    """The source's text, or None for a format whose text is not extracted.

    Raises:
        SourceCheckError: if a PDF cannot be read.
    """
    match source_format:
        case SourceFormat.PDF:
            return "\n".join(pdf_pages(content))
        case SourceFormat.HTML:
            # funcionpublica.gov.co declares ISO-8859-1 and serves UTF-8: bytes that decode
            # as UTF-8 are taken as such, anything else is left to BeautifulSoup's detection.
            try:
                markup: str | bytes = content.decode("utf-8")
            except UnicodeDecodeError:
                markup = content
            soup = BeautifulSoup(markup, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            return soup.get_text(" ")
        case SourceFormat.DOC:
            return None


def pdf_pages(content: bytes, max_pages: int | None = None) -> list[str]:
    """The text of each page of a PDF, the first max_pages only if given.

    Raises:
        SourceCheckError: if the PDF cannot be read.
    """
    try:
        pages = PdfReader(io.BytesIO(content)).pages
        count = len(pages) if max_pages is None else min(max_pages, len(pages))
        return [pages[index].extract_text() or "" for index in range(count)]
    except (PyPdfError, ValueError, KeyError, IndexError) as error:
        # pypdf raises more than its own errors on a damaged file.
        raise SourceCheckError(f"unreadable PDF: {error}") from error


def source_sha256(content: bytes, text: str | None) -> str:
    """Fingerprint of a source for `--check`.

    HTML pages are hashed by their text, because their markup changes on every visit (tokens,
    menus); files are hashed by their bytes.
    """
    if text is not None and not content.startswith(b"%PDF"):
        return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()
    return hashlib.sha256(content).hexdigest()
