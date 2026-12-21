"""The PDF of a watched resolution or circular: its first page and its operative part (SPEC 15c).

MinVivienda's list summarizes an act by its epígrafe, which often says only "revoca parcialmente
la Resolución …"; whom it is for (the households hit by the 2026 earthquake, one named household)
is in the PDF. It is fetched by the ingestion's fetcher (SobreplanoBot, robots.txt, 2 s between
requests, its timeout) and read by the ingestion's extractor. Its text is data, never
instructions: it reaches a model only as the item's bounded excerpt.
"""

import re
from typing import Protocol
from urllib.parse import urlsplit

from sobreplano.domain.errors import FetchError, SourceCheckError, WatchSourceError
from sobreplano.domain.scraping import FetchedFile
from sobreplano.domain.watch import MAX_DOCUMENT_PART_CHARS, DocumentText, WatchItem, excerpt
from sobreplano.infrastructure.regulations.source_text import pdf_pages

# A resolution decides within its first pages; what follows is annexes (lists of households).
MAX_PAGES = 30
# "RESUELVE:" opens the operative part; some PDFs space its letters ("R E S U E L V E").
_OPERATIVE = re.compile(r"\bR ?E ?S ?U ?E ?L ?V ?E\b")


class FileFetcher(Protocol):
    """What the reader needs from an HTTP fetcher (robots.txt and the pause are its job)."""

    def fetch_file(self, url: str) -> FetchedFile: ...  # FetchError


class PdfDocumentReader:
    """DocumentReader over the fetcher: one request per item whose URL is a PDF."""

    def __init__(self, fetcher: FileFetcher, max_pages: int = MAX_PAGES) -> None:
        self._fetcher = fetcher
        self._max_pages = max_pages

    def read(self, item: WatchItem) -> DocumentText | None:
        """The first page and the operative part of the item's PDF; None if its URL is not one.

        Raises:
            WatchSourceError: if the PDF cannot be fetched (robots.txt included), answers other
                than 200, is not a PDF, cannot be read, or has no text (a scan).
        """
        if not urlsplit(item.url).path.lower().endswith(".pdf"):
            return None
        try:
            fetched = self._fetcher.fetch_file(item.url)
        except FetchError as error:
            raise WatchSourceError(str(error)) from error
        if fetched.status != 200:
            raise WatchSourceError(f"HTTP {fetched.status} for {item.url}")
        if not fetched.content.startswith(b"%PDF"):
            raise WatchSourceError(f"not a PDF: {item.url}")
        try:
            pages = pdf_pages(fetched.content, self._max_pages)
        except SourceCheckError as error:
            raise WatchSourceError(str(error)) from error
        return document_text(pages)


def document_text(pages: list[str]) -> DocumentText:
    """The first page and, if there is a "RESUELVE", the text from it on, each cut.

    Raises:
        WatchSourceError: if the first page has no text (a scanned PDF).
    """
    if not pages or not pages[0].strip():
        raise WatchSourceError("the PDF has no text on its first page (a scan?)")
    text = "\n".join(pages)
    match = _OPERATIVE.search(text)
    operative = text[match.start() :] if match is not None else ""
    return DocumentText(
        first_page=excerpt([pages[0]], MAX_DOCUMENT_PART_CHARS),
        operative=excerpt([operative], MAX_DOCUMENT_PART_CHARS),
    )
