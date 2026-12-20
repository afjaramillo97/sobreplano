"""Fixed pages the corpus watch fingerprints (SPEC 15c): a caja, the FNA and MinVivienda's
consultations and press room.

Each page is one source, so one that fails does not hide the others and its failures are
counted on their own. The main text is taken with the page's selector, normalized without its
volatile lines, and compared with the last snapshot; a change becomes an item with the diff.
The pages and their selectors are in docs/regulations.md ("Fixed pages").
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from bs4 import BeautifulSoup

from sobreplano.domain.errors import FetchError, WatchSourceError
from sobreplano.domain.scraping import FetchedPage
from sobreplano.domain.watch import (
    ItemKind,
    SourceResult,
    WatchItem,
    WatchMode,
    WatchRequest,
    page_diff,
    page_snapshot,
)

SOURCE_PREFIX = "page"
_BLOCKS = ("p", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "div", "br")


class PageFetcher(Protocol):
    """What the source needs from an HTTP fetcher (robots.txt and the pause are its job)."""

    def fetch(self, url: str) -> FetchedPage: ...  # FetchError


@dataclass(frozen=True)
class WatchedPage:
    """A page to fingerprint: where its main text is and what changes on every visit."""

    slug: str
    title: str
    url: str
    selector: str  # every match is kept, in order (a list of rows is many matches)
    volatile: tuple[str, ...] = ()  # regexes on normalized lines, see normalize_page_text
    modes: frozenset[WatchMode] = frozenset({WatchMode.WEEKLY})


# Checked by hand on 2026-12-20. Comfama is not here: it answers bots with a challenge, so it is
# watched through Tavily only (owner's decision).
WATCHED_PAGES = (
    WatchedPage(
        slug="comfenalco-subsidio-vivienda",
        title="Comfenalco Antioquia, subsidio de vivienda",
        url="https://www.comfenalcoantioquia.com.co/personas/servicios/subsidios/subsidio+de+vivienda",
        selector="main",
        volatile=(r"^z7_\w+$", r"^web content viewer$", r"^\{\}$"),
        # Amounts in pesos change each January: daily in the window, like the wage.
        modes=frozenset({WatchMode.WEEKLY, WatchMode.DAILY}),
    ),
    WatchedPage(
        slug="fna-credito-hipotecario",
        title="FNA, crédito hipotecario",
        url="https://www.fna.gov.co/personas/vivienda/credito-hipotecario",
        selector="#main-content",
    ),
    WatchedPage(
        slug="minvivienda-consultas",
        title="MinVivienda, proyectos normativos en consulta pública",
        url="https://www.minvivienda.gov.co/participa/consulta-ciudadana",
        selector=".region-content table tr",
    ),
    WatchedPage(
        slug="minvivienda-prensa",
        title="MinVivienda, sala de prensa",
        url="https://www.minvivienda.gov.co/comunicaciones",
        selector=".region-content .views-row",
    ),
)


class PageWatchSource:
    """One fixed page: a new fingerprint is an item with what changed (up to 2,000 chars)."""

    def __init__(self, fetcher: PageFetcher, page: WatchedPage) -> None:
        self._fetcher = fetcher
        self._page = page

    @property
    def name(self) -> str:
        """page:<slug>, the key of its state and failures."""
        return f"{SOURCE_PREFIX}:{self._page.slug}"

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Whether any of the run's modes is one of the page's."""
        return bool(modes & self._page.modes)

    def collect(self, request: WatchRequest) -> SourceResult:
        """Fetch the page and compare it with request.known["text"].

        The first run keeps a baseline and reports nothing. known gets the new text and its
        fingerprint.

        Raises:
            WatchSourceError: if the page cannot be fetched, answers other than 200, or its
                selector matches nothing (its markup changed).
        """
        page = self._page
        try:
            fetched = self._fetcher.fetch(page.url)
        except FetchError as error:
            raise WatchSourceError(f"{self.name}: {error}") from error
        if fetched.status != 200:
            raise WatchSourceError(f"{self.name}: HTTP {fetched.status}")
        text = main_text(fetched.html, page.selector)
        if not text.strip():
            raise WatchSourceError(f"{self.name}: {page.selector!r} matched nothing")
        snapshot = page_snapshot(page.url, text, page.volatile)
        known = {"text": snapshot.text, "sha256": snapshot.sha256}
        before = request.known.get("sha256")
        if before is None:
            return SourceResult(known=known, notes=[f"{self.name}: baseline"])
        if before == snapshot.sha256:
            return SourceResult(known=known)
        item = WatchItem(
            source=self.name,
            external_id=snapshot.sha256[:16],
            kind=ItemKind.PAGE,
            title=f"{page.title}: la página cambió",
            url=page.url,
            entity=page.title.split(",")[0],
            excerpt=page_diff(request.known.get("text", ""), snapshot.text),
        )
        return SourceResult(items=[item], known=known)


def main_text(html: str, selector: str) -> str:
    """The page's main text: one line per block of a single match, one per match of many.

    A selector that matches one element (main) gives its paragraphs, list items and rows as
    lines; one that matches many (table rows, news items) gives each match as one line, so a
    diff shows whole rows. Scripts, styles, navigation and forms are dropped.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "form"]):
        tag.decompose()
    matches = soup.select(selector)
    if len(matches) > 1:
        return "\n".join(" ".join(match.get_text(" ").split()) for match in matches)
    for tag in soup.find_all(_BLOCKS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    return "\n".join(match.get_text(" ") for match in matches)


def page_sources(
    fetcher: PageFetcher, pages: Sequence[WatchedPage] = WATCHED_PAGES
) -> list[PageWatchSource]:
    """One source per watched page."""
    return [PageWatchSource(fetcher, page) for page in pages]
