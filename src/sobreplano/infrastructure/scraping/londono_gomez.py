"""Deterministic parser for Londoño Gómez: listing links, pagination, canonical URL, clean text."""

import logging
import re
import unicodedata
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from sobreplano.domain.catalog import GeoPoint, Municipality, SaleStatus
from sobreplano.domain.errors import DomainValidationError, PageParseError
from sobreplano.domain.media import (
    MATTERPORT_HOST,
    MediaPolicy,
    ProjectMedia,
    media_from_candidates,
)
from sobreplano.domain.scraping import FetchedPage, ParsedProjectPage
from sobreplano.infrastructure.scraping.geo_links import location_from_links, short_map_link
from sobreplano.infrastructure.scraping.media_links import (
    TOTAL_AREA,
    MediaSelectors,
    images_indexable,
    media_candidates,
    says_sold,
)
from sobreplano.infrastructure.scraping.page_labels import (
    head_texts,
    housing_class,
    link_hrefs,
    names_other_use,
    whatsapp_number,
)
from sobreplano.infrastructure.scraping.page_text import clean_text

logger = logging.getLogger(__name__)

BASE_URL = "https://londonogomez.com"
HOSTS = {"londonogomez.com", "www.londonogomez.com"}
# Project pages since the WordPress site (2026-11-26).
PROJECT_PATH = re.compile(r"^/proyecto-vivienda/antioquia/([a-z0-9-]+)/([a-z0-9-]+)/?$")
# The plural form is the Drupal site's: kept so `evals extraction build` can still re-parse
# the pages stored before the move.
CANONICAL_PATH = re.compile(r"^/proyectos?-vivienda/antioquia/([a-z0-9-]+)/([a-z0-9-]+)/?$")
SKIPPED_SLUG_WORDS = ("outlet", "prueba")
# The WordPress site renamed these slugs (checked on 2026-11-30). Projects are found by slug
# first, so the stored slug is kept: the price history and the public URL stay the same.
SLUG_ALIASES: dict[str, str] = {
    "avenida-central": "avenida-central-el-poblado",
    "bosque-alto": "bosque-alto-apartamentos",
    "costa-azul": "costa-azul-apartamentos",
    "cristtali": "cristtalli-apartamentos",
    "ferrara": "ferrara-del-rio",
    "florencia": "florencia-del-rio",
    "graz": "graz-del-rio",
    "linz": "linz-del-rio",
}
# Removed before the clean text: other projects' cards with their prices, and blog posts.
# Either would put another page's content in this one and change its clean-text hash.
NOISE_SELECTORS = [".elementor-widget-loop-grid"]
# The dollar and euro references next to each price follow the exchange rate, so they
# change every business day and would make the clean-text hash never repeat.
CURRENCY_LABELS = ("usd", "euro")
# Media URLs, checked on the raw HTML of 2026-12-08 (SPEC 14, step 1; see
# docs/scrapers/londono-gomez.md). The gallery's small variant is Elementor's 420 px crop;
# the originals have no fixed width.
MEDIA_POLICY = MediaPolicy(
    image_hosts=frozenset({"londonogomez.com"}),
    tour_hosts=frozenset(
        {MATTERPORT_HOST, "onelinkapps.com", "visualid-arq.com", "360.tres31.com", "umbra3d.studio"}
    ),
    thumb_width=420,
)
BLOCK_TITLE = ".elementor-heading-title"
# The badge next to the project's type, in the page's header (checked on 2026-12-21).
SALE_BADGES = {
    "lanzamiento": SaleStatus.LAUNCH,
    "en venta": SaleStatus.SELLING,
    "construcción y venta": SaleStatus.SELLING,
    "entrega inmediata": SaleStatus.SELLING,
    "completamente vendido": SaleStatus.SOLD_OUT,
}
PLAN_LINK = '.elementor-widget-image a[href*="/wp-content/uploads/"]'


def unit_type_blocks(soup: BeautifulSoup) -> list[Tag]:
    """Unit type blocks: the container two levels above a plan image, with "Área total".

    A container with more than one plan image is not a block: its plans could not be told
    apart (checked on all 143 blocks of 2026-12-08).
    """
    blocks: list[Tag] = []
    for link in soup.select(PLAN_LINK):
        widget = link.find_parent(class_="elementor-widget-image")
        block = widget.parent.parent if widget and widget.parent else None
        if not isinstance(block, Tag) or block in blocks:
            continue
        if TOTAL_AREA.search(block.get_text(" ", strip=True)) and len(block.select(PLAN_LINK)) == 1:
            blocks.append(block)
    return blocks


MEDIA_SELECTORS = MediaSelectors(
    gallery=".elementor-widget-image-carousel .swiper-slide:not(.swiper-slide-duplicate) a[href]",
    unit_blocks=unit_type_blocks,
    unit_plan=PLAN_LINK,
    unit_tour=None,  # no block has its own tour
    unit_name=BLOCK_TITLE,
    project_tours=".video-360 iframe[src]",  # the page's other iframes are forms
    videos='img[src*="img.youtube.com/vi/"]',  # thumbnails only: no iframe in the HTML
    wordpress_sizes=True,
)


class LondonoGomezSite:
    """DeveloperSite for londonogomez.com, WordPress site (selectors checked on 2026-11-30)."""

    slug = "londono-gomez"
    name = "Londoño Gómez"
    website_url = BASE_URL
    listing_url = f"{BASE_URL}/proyectos-vivienda/"

    def project_urls(self, listing_html: str) -> list[str]:
        """Absolute project URLs of one listing page in Aburrá Valley municipalities.

        Takes every link to /proyecto-vivienda/antioquia/{municipality}/{slug}/ and skips
        those whose municipality is not a Municipality or whose slug says "outlet" or
        "prueba". Each URL once, in page order: the carousel repeats the first page's.
        """
        soup = BeautifulSoup(listing_html, "html.parser")
        urls: list[str] = []
        for link in soup.select("a[href]"):
            href = link.get("href")
            if not isinstance(href, str):
                continue
            url = urljoin(BASE_URL, href)
            parsed = urlparse(url)
            match = PROJECT_PATH.match(parsed.path)
            if parsed.hostname not in HOSTS or match is None:
                continue
            if municipality_from_name(match.group(1)) is None or _skipped(match.group(2)):
                continue
            if url not in urls:
                urls.append(url)
        return urls

    def next_listing_url(self, listing_html: str) -> str | None:
        """The "Siguiente" link of the listing's pagination (?e-page-…=N), or None."""
        soup = BeautifulSoup(listing_html, "html.parser")
        link = soup.select_one("a.page-numbers.next[href]")
        href = link.get("href") if link else None
        if not isinstance(href, str):
            return None
        url = urljoin(BASE_URL, href)
        return url if urlparse(url).hostname in HOSTS else None

    def parse_project(self, page: FetchedPage) -> ParsedProjectPage | None:
        """Canonical URL, municipality, slug, location and clean text of a project page.

        Returns None when the canonical URL is not a housing page in a Municipality or its
        slug says "outlet" or "prueba": the page is out of scope and must not be stored or
        extracted. A renamed slug comes back as the stored one (SLUG_ALIASES).

        Raises:
            PageParseError: if the canonical link is missing, or the coordinates of an
                in-scope page fall outside the Aburrá Valley. A page with no map link and
                no manual location is not an error: its location is None.
        """
        soup = BeautifulSoup(page.html, "html.parser")
        canonical = soup.select_one('link[rel="canonical"]')
        canonical_url = canonical.get("href") if canonical else None
        if not isinstance(canonical_url, str):
            raise PageParseError(f"no canonical link in {page.url}")

        parsed = urlparse(canonical_url)
        match = CANONICAL_PATH.match(parsed.path)
        if parsed.hostname not in HOSTS or match is None:
            return None
        municipality = municipality_from_name(match.group(1))
        if municipality is None or _skipped(match.group(2)):
            return None
        slug = SLUG_ALIASES.get(match.group(2), match.group(2))

        # The header menu and the footer link the company's offices on Google Maps: they
        # must go before the map search, or the office would be the project's location.
        for chrome in soup.select("header, footer"):
            chrome.decompose()
        location = self._location(soup, slug, canonical_url)
        # The loop grids carry other projects' images and sale badges: both after the noise,
        # before the clean text, which removes the links from the soup.
        _drop_noise(soup)
        sale_status = _sale_status(soup, canonical_url)
        declared = housing_class(head_texts(soup))
        whatsapp = whatsapp_number(link_hrefs(soup, "a[href]"))
        map_link = short_map_link(soup) if location is None else None
        media = _media(soup, canonical_url)
        _sold_marks_after_names(soup)
        return ParsedProjectPage(
            canonical_url=canonical_url,
            municipality=municipality,
            slug=slug,
            location=location,
            text=clean_text(soup),
            media=media,
            sale_status=sale_status,
            housing_class=declared,
            whatsapp_number=whatsapp,
            map_link=map_link,
        )

    def _location(self, soup: BeautifulSoup, slug: str, canonical_url: str) -> GeoPoint | None:
        # Must run before clean_text, which removes the links from the soup.
        try:
            return location_from_links(soup, slug)
        except DomainValidationError as error:
            raise PageParseError(f"{canonical_url}: {error}") from error


def municipality_from_name(name: str) -> Municipality | None:
    """Municipality from a label ("La Estrella") or URL segment ("la-estrella")."""
    without_accents = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    key = re.sub(r"[\s-]+", "_", without_accents.strip().lower())
    try:
        return Municipality(key)
    except ValueError:
        return None


def _sale_status(soup: BeautifulSoup, canonical_url: str) -> SaleStatus:
    """What the page's badge says, unless every unit type is marked as sold.

    Graz keeps "Construcción y venta" with its six unit types sold (2026-12-21). A page with
    neither badge nor unit types is NOT_HOUSING only if its title names another use, as
    Vivaltta's: a redesign that breaks both selectors must not empty the catalog.
    """
    blocks = unit_type_blocks(soup)
    badge = soup.select_one(".estado-badge")
    if badge is None:
        if not blocks and names_other_use(" ".join(head_texts(soup))):
            return SaleStatus.NOT_HOUSING
        logger.warning("no sale badge at %s: did the site change?", canonical_url)
        return SaleStatus.UNKNOWN
    header = badge.find_parent(class_="e-con-full")
    project_type = header.select_one(BLOCK_TITLE) if header else None
    if project_type is not None and names_other_use(project_type.get_text(" ", strip=True)):
        return SaleStatus.NOT_HOUSING
    if blocks and all(
        any(says_sold(title.get_text(" ", strip=True)) for title in block.select(BLOCK_TITLE))
        for block in blocks
    ):
        return SaleStatus.SOLD_OUT
    label = badge.get_text(" ", strip=True)
    status = SALE_BADGES.get(label.casefold())
    if status is None:
        logger.warning("unknown sale badge %r at %s", label[:40], canonical_url)
        return SaleStatus.UNKNOWN
    return status


def _sold_marks_after_names(soup: BeautifulSoup) -> None:
    """Put each block's "Vendido" right after its title instead of before it.

    In plain text a mark before the title reads as the end of the previous unit type: the
    model missed the seven sold ones of Atlántica (2026-12-21).
    """
    for block in unit_type_blocks(soup):
        titles = block.select(BLOCK_TITLE)
        marks = [title for title in titles if says_sold(title.get_text(" ", strip=True))]
        names = [title for title in titles if title not in marks]
        if marks and names:
            names[0].insert_after(marks[0].extract())


def _media(soup: BeautifulSoup, canonical_url: str) -> tuple[ProjectMedia, ...]:
    def rejected(url: str, reason: str) -> None:
        logger.info("media URL dropped at %s: %s (%s)", canonical_url, url, reason)

    return media_from_candidates(
        media_candidates(soup, f"{BASE_URL}/", MEDIA_SELECTORS),
        MEDIA_POLICY,
        index_images=images_indexable(soup),
        on_reject=rejected,
    )


def _skipped(slug: str) -> bool:
    return any(word in slug for word in SKIPPED_SLUG_WORDS)


def _drop_noise(soup: BeautifulSoup) -> None:
    for noise in soup.select(", ".join(NOISE_SELECTORS)):
        noise.decompose()
    for label in soup.select(".elementor-icon-list-item .text-desde"):
        if label.get_text(strip=True).rstrip(":").casefold() in CURRENCY_LABELS:
            item = label.find_parent("li")
            if item is not None:
                item.decompose()
