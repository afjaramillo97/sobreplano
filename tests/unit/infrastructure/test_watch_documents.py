"""Unit tests for reading the PDF of a watched resolution or circular, without network (SPEC 15c).

The two PDFs are recorded from minvivienda.gov.co on 2026-12-21 and trimmed. Circular 0015 de
2026 (issue #73): its first page as published, which names no one. Resolución 1048 de 2026
(issue #74): its first page as published, then its operative part with the household's name,
ID and cédula replaced by placeholders and its table and signatures left out.
"""

from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from sobreplano.domain.errors import FetchError, WatchSourceError
from sobreplano.domain.scraping import FetchedFile
from sobreplano.domain.watch import MAX_EXCERPT_CHARS, ItemKind, WatchItem, is_noise
from sobreplano.infrastructure.scraping.http_fetcher import USER_AGENT, HttpFetcher
from sobreplano.infrastructure.watch.documents import PdfDocumentReader, document_text

FIXTURES = Path(__file__).parent / "fixtures" / "watch"
CIRCULAR_URL = "https://www.minvivienda.gov.co/sites/default/files/normativa/circular-0015-2026.pdf"
RESOLUTION_URL = "https://www.minvivienda.gov.co/sites/default/files/normativa/1048-2026.pdf"
FILES = {
    CIRCULAR_URL: FIXTURES / "circular-0015-2026.pdf",
    RESOLUTION_URL: FIXTURES / "resolucion-1048-2026.pdf",
}


def _item(kind: ItemKind, url: str, excerpt: str = "") -> WatchItem:
    return WatchItem(
        source="minvivienda",
        external_id=url,
        kind=kind,
        title="Circular 0015 - 2026" if kind is ItemKind.CIRCULAR else "Resolución 1048 - 2026",
        url=url,
        number="0015" if kind is ItemKind.CIRCULAR else "1048",
        issued_on=date(2026, 12, 18),
        entity="Fonvivienda",
        excerpt=excerpt,
    )


class FakeFiles:
    """Serves the recorded PDFs by URL and records what was asked."""

    def __init__(self, status: int = 200, content: bytes | None = None) -> None:
        self.status = status
        self.content = content
        self.asked: list[str] = []

    def fetch_file(self, url: str) -> FetchedFile:
        self.asked.append(url)
        if url.endswith("robots-blocked.pdf"):
            raise FetchError(f"robots.txt disallows {url}")
        content = self.content if self.content is not None else FILES[url].read_bytes()
        return FetchedFile(
            url=url,
            status=self.status,
            content=content,
            content_type="application/pdf",
            fetched_at=datetime.now(UTC),
        )


def test_the_circular_is_read_from_its_first_page() -> None:
    document = PdfDocumentReader(FakeFiles()).read(_item(ItemKind.CIRCULAR, CIRCULAR_URL))
    assert document is not None
    assert document.operative == ""  # a circular has no RESUELVE
    assert len(document.first_page) <= 3_000
    excerpt = document.excerpt()
    assert len(excerpt) <= MAX_EXCERPT_CHARS
    # What the list's summary did not say: the call is for the 2026 earthquake's regions.
    assert "sismo ocurrido el 10 de agosto de 2026" in excerpt
    assert "Caldas, Chocó, Quindío, Risaralda y Valle del Cauca" in excerpt
    assert "Resolución 897 del 26 de noviembre de 2026" in excerpt
    assert "Página 2" not in document.text
    assert not is_noise(_item(ItemKind.CIRCULAR, CIRCULAR_URL, excerpt), document.text)


def test_the_resolution_brings_its_operative_part_and_is_noise() -> None:
    document = PdfDocumentReader(FakeFiles()).read(_item(ItemKind.RESOLUTION, RESOLUTION_URL))
    assert document is not None
    # Its first page names no household: only the operative part shows it is individual.
    assert "hogar con ID" not in document.first_page
    assert document.operative.startswith("RESUELVE: Artículo 1. Revocar parcialmente")
    excerpt = document.excerpt()
    assert len(excerpt) <= MAX_EXCERPT_CHARS
    assert "se revoca parcialmente la Resolución nro. 1723" in excerpt
    assert "\n\nRESUELVE:" in excerpt
    item = _item(ItemKind.RESOLUTION, RESOLUTION_URL, excerpt)
    assert is_noise(item, document.text)


def test_a_url_that_is_not_a_pdf_is_not_fetched() -> None:
    files = FakeFiles()
    item = _item(ItemKind.RESOLUTION, "https://www.minvivienda.gov.co/normativa/resolucion-1048")
    assert PdfDocumentReader(files).read(item) is None
    assert files.asked == []


@pytest.mark.parametrize(
    ("files", "url", "message"),
    [
        (FakeFiles(status=404), RESOLUTION_URL, "HTTP 404"),
        (FakeFiles(content=b"<html>login</html>"), RESOLUTION_URL, "not a PDF"),
        (FakeFiles(content=b"%PDF-1.4 truncated"), RESOLUTION_URL, "unreadable PDF"),
        (FakeFiles(), "https://www.minvivienda.gov.co/robots-blocked.pdf", "robots.txt"),
    ],
)
def test_what_cannot_be_read_is_a_source_error(files: FakeFiles, url: str, message: str) -> None:
    with pytest.raises(WatchSourceError, match=message):
        PdfDocumentReader(files).read(_item(ItemKind.RESOLUTION, url))


def test_a_scanned_pdf_without_text_is_a_source_error() -> None:
    with pytest.raises(WatchSourceError, match="no text"):
        document_text(["  \n ", "RESUELVE: algo"])


def test_spaced_resuelve_is_found_and_long_parts_are_cut() -> None:
    document = document_text(["Encabezado " * 400, "Que… R E S U E L V E: " + "Artículo. " * 500])
    assert document.operative.startswith("R E S U E L V E:")
    assert len(document.first_page) <= 3_000
    assert len(document.operative) <= 3_000


def test_the_reader_uses_the_ingestion_fetcher_rules() -> None:
    asked: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /privado/\n")
        return httpx.Response(200, content=FILES[RESOLUTION_URL].read_bytes())

    pauses: list[float] = []
    with HttpFetcher(transport=httpx.MockTransport(handler), sleep=pauses.append) as fetcher:
        reader = PdfDocumentReader(fetcher)
        assert reader.read(_item(ItemKind.RESOLUTION, RESOLUTION_URL)) is not None
        blocked = "https://www.minvivienda.gov.co/privado/1048-2026.pdf"
        with pytest.raises(WatchSourceError, match=r"robots\.txt"):
            reader.read(_item(ItemKind.RESOLUTION, blocked))
    assert [r.url.path for r in asked] == [
        "/robots.txt",
        "/sites/default/files/normativa/1048-2026.pdf",
    ]
    assert {r.headers["user-agent"] for r in asked} == {USER_AGENT}
    assert pauses  # it waited between robots.txt and the PDF
