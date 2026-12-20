"""MinVivienda's list of norms and its drafts open for comments (SPEC 15c).

The list at /normativa is a server-rendered Drupal view, newest "Fecha de Norma" first, 20 a
page. Only ?tipo= and ?page= are used: its year and entity facets (f[…]) are disallowed by
robots.txt. The structure is in docs/regulations.md ("MinVivienda's list of norms").
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Protocol
from urllib.parse import urlencode, urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, Tag

from sobreplano.domain.errors import FetchError, WatchSourceError
from sobreplano.domain.scraping import FetchedPage
from sobreplano.domain.watch import (
    ItemKind,
    SourceResult,
    WatchItem,
    WatchMode,
    WatchRequest,
    excerpt,
    parse_norm_heading,
)

LIST_URL = "https://www.minvivienda.gov.co/normativa"
SOURCE = "minvivienda"
BOGOTA = ZoneInfo("America/Bogota")
# About 20 resolutions a week; a backtest over three months reads about 13 pages of them.
MAX_PAGES = {"Decreto": 5, "Circular": 5, "Resolución": 20}
# The list is sorted by the norm's date, but a norm may be published days later (Resolución
# 0952 de 2026: dated 15 December, published the 17th). Items count by publication date, and
# paging stops once the norm's date is this much older than since.
PUBLICATION_LAG = timedelta(days=14)


class ListFetcher(Protocol):
    """What the source needs from an HTTP fetcher (robots.txt and the pause are its job)."""

    def fetch(self, url: str) -> FetchedPage: ...  # FetchError


class MinViviendaNormativaSource:
    """Each type of norm, page by page: items published on or after request.since."""

    name = SOURCE

    def __init__(
        self,
        fetcher: ListFetcher,
        types: Sequence[str] = ("Decreto", "Circular", "Resolución"),
        max_pages: dict[str, int] | None = None,
    ) -> None:
        # max_pages is raised by a backtest, which walks months back.
        self._fetcher = fetcher
        self._types = list(types)
        self._max_pages = max_pages or MAX_PAGES

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Weekly runs only: the daily window watches the wage, which MinVivienda does not set."""
        return WatchMode.WEEKLY in modes

    def collect(self, request: WatchRequest) -> SourceResult:
        """Items of every type published on or after request.since.

        Raises:
            WatchSourceError: if a page cannot be fetched, answers other than 200, or has no
                rows (its markup changed).
        """
        items: dict[str, WatchItem] = {}
        notes: list[str] = []
        for norm_type in self._types:
            found, pages = self._collect_type(norm_type, request)
            for item in found:
                items.setdefault(item.external_id, item)
            notes.append(f"minvivienda {norm_type}: {len(found)} in {pages} pages")
        return SourceResult(items=list(items.values()), notes=notes)

    def _collect_type(self, norm_type: str, request: WatchRequest) -> tuple[list[WatchItem], int]:
        found: list[WatchItem] = []
        limit = self._max_pages.get(norm_type, 5)
        for page in range(limit):
            done = False
            for row in self._rows(norm_type, page):
                item = parse_row(row)
                if item is None:
                    continue
                published = _row_date(row, ".views-field-created") or item.issued_on
                if request.covers(published):
                    found.append(item)
                if item.issued_on is not None and item.issued_on < request.since - PUBLICATION_LAG:
                    done = True
            if done:
                return found, page + 1
        return found, limit

    def _rows(self, norm_type: str, page: int) -> list[Tag]:
        url = f"{LIST_URL}?{urlencode({'tipo': norm_type, 'page': page})}"
        try:
            fetched = self._fetcher.fetch(url)
        except FetchError as error:
            raise WatchSourceError(f"minvivienda: {error}") from error
        if fetched.status != 200:
            raise WatchSourceError(f"minvivienda: HTTP {fetched.status} for {url}")
        rows = BeautifulSoup(fetched.html, "html.parser").select(".views-row")
        if not rows:
            raise WatchSourceError(f"minvivienda: no rows in {url}; did the markup change?")
        return rows


def parse_row(row: Tag) -> WatchItem | None:
    """A list row as a WatchItem, or None if it has no title link or names no norm."""
    link = row.select_one(".listing-title a[href]")
    if link is None:
        return None
    heading = " ".join(link.get_text(" ").split())
    parsed = parse_norm_heading(heading)
    if parsed is None:
        return None
    kind, number, _ = parsed
    detail_url = urljoin(LIST_URL, str(link["href"]))
    file_link = row.select_one(".views-field-field-legal-regulation-file a[href]")
    url = urljoin(LIST_URL, str(file_link["href"])) if file_link is not None else detail_url
    topic = row.select_one(".views-field-field-topic")
    summary = row.select_one(".views-field-field-summary")
    return WatchItem(
        source=SOURCE,
        external_id=str(link["href"]),
        kind=kind,
        title=heading,
        url=url,
        number=number,
        issued_on=_row_date(row, ".views-field-field-legal-regulation-date"),
        entity=_text(topic) or None,
        excerpt=excerpt([_text(summary)]),
    )


def _row_date(row: Tag, field: str) -> date | None:
    # Dates are printed in Bogotá time and carried as ISO timestamps in datetime=.
    time = row.select_one(f"{field} time[datetime]")
    if time is None:
        return None
    try:
        moment = datetime.fromisoformat(str(time["datetime"]).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.astimezone(BOGOTA).date()


def _text(tag: Tag | None) -> str:
    return " ".join(tag.get_text(" ").split()) if tag is not None else ""


CONSULTAS_URL = "https://www.minvivienda.gov.co/participa/consulta-ciudadana"
CONSULTAS_SOURCE = "minvivienda-consultas"
CONSULTAS_MAX_PAGES = 4  # 30 rows a page: a page covers about two months of drafts


class MinViviendaConsultasSource:
    """Drafts of norms MinVivienda opens for comments: one item per row of the table of
    normative instruments, dated by its publication.

    The table keeps past rows, so a backtest reads them as they were published. The pager of
    that table is ?page=0,,N (the page holds three views).
    """

    name = CONSULTAS_SOURCE

    def __init__(self, fetcher: ListFetcher, max_pages: int = CONSULTAS_MAX_PAGES) -> None:
        self._fetcher = fetcher
        self._max_pages = max_pages

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Weekly runs only: a draft stays open for comments about 15 days."""
        return WatchMode.WEEKLY in modes

    def collect(self, request: WatchRequest) -> SourceResult:
        """Rows published within the request's dates, newest first, page by page.

        Raises:
            WatchSourceError: if a page cannot be fetched, answers other than 200, or its table
                has no rows (its markup changed).
        """
        items: list[WatchItem] = []
        pages = 0
        for page in range(self._max_pages):
            pages += 1
            url = CONSULTAS_URL if page == 0 else f"{CONSULTAS_URL}?page=0%2C%2C{page}"
            older = False
            for row in self._rows(url):
                item = parse_consulta_row(row)
                if item is None:
                    continue
                if request.covers(item.issued_on):
                    items.append(item)
                if item.issued_on is not None and item.issued_on < request.since:
                    older = True
            if older:
                break
        return SourceResult(items=items, notes=[f"{self.name}: {len(items)} in {pages} pages"])

    def _rows(self, url: str) -> list[Tag]:
        try:
            fetched = self._fetcher.fetch(url)
        except FetchError as error:
            raise WatchSourceError(f"{self.name}: {error}") from error
        if fetched.status != 200:
            raise WatchSourceError(f"{self.name}: HTTP {fetched.status} for {url}")
        table = BeautifulSoup(fetched.html, "html.parser").select_one("table")
        rows: list[Tag] = list(table.select("tbody tr")) if table is not None else []
        if not rows:
            raise WatchSourceError(f"{self.name}: no rows in {url}; did the markup change?")
        return rows


def parse_consulta_row(row: Tag) -> WatchItem | None:
    """A row of the consultations table as a draft item, or None without a title link."""
    link = row.select_one("td.views-field-title a[href]")
    if link is None:
        return None
    title = " ".join(link.get_text(" ").split())
    published = _iso_date(_text(row.select_one("td.views-field-field-fecha-de-publicacion")))
    closes = _text(row.select_one("td.views-field-field-fecha-de-despublicacion"))
    topic = _text(row.select_one("td.views-field-field-cp-tematica"))
    return WatchItem(
        source=CONSULTAS_SOURCE,
        external_id=str(link["href"]),
        kind=ItemKind.DRAFT,
        title=title[:300],
        url=urljoin(CONSULTAS_URL, str(link["href"])),
        issued_on=published,
        entity=topic or None,
        excerpt=excerpt(
            [f"Proyecto normativo en consulta pública: {title}", f"Comentarios hasta {closes}."]
        ),
    )


def _iso_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        return None
