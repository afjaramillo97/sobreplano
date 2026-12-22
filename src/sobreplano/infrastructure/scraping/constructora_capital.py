"""Deterministic parser for Constructora Capital: listing, zone table, map link, clean text."""

import logging
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from sobreplano.domain.catalog import GeoPoint, Municipality, SaleStatus
from sobreplano.domain.errors import DomainValidationError, PageParseError
from sobreplano.domain.media import (
    MATTERPORT_HOST,
    MediaPolicy,
    ProjectMedia,
    media_from_candidates,
)
from sobreplano.domain.scraping import FetchedPage, ParsedProjectPage, valid_from_price
from sobreplano.infrastructure.scraping.geo_links import location_from_links
from sobreplano.infrastructure.scraping.media_links import (
    MediaSelectors,
    css_blocks,
    images_indexable,
    media_candidates,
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

BASE_URL = "https://www.constructoracapital.com"
HOSTS = {"constructoracapital.com", "www.constructoracapital.com"}
# /proyecto/1/medellin-y-alrededores/{zone}/{id}/{slug}; cards link to it relatively.
PROJECT_PATH = re.compile(
    r"^/?proyecto/1/medellin-y-alrededores/([a-z0-9-]+)/(\d+)/([a-z0-9-]+)/?$"
)
# Project slugs are unique across developers and Capital's are short ("axis", "lino").
SLUG_PREFIX = "capital-"

# The URL zone is sometimes a neighborhood, so the municipality comes from this table,
# never from the model. Checked on 2026-11-02 (docs/scrapers/constructora-capital.md);
# camino-verde from the Verde Olivo page's map, Waze path and sales room address.
CAPITAL_ZONES: dict[str, Municipality] = {
    "envigado": Municipality.ENVIGADO,
    "loma-del-escobero": Municipality.ENVIGADO,
    "camino-verde": Municipality.ENVIGADO,
    "itagui": Municipality.ITAGUI,
    "bello": Municipality.BELLO,
    "santa-ana": Municipality.BELLO,
    "bello-santa-ana": Municipality.BELLO,
    "niquia": Municipality.BELLO,
    "sabaneta": Municipality.SABANETA,
    "la-estrella": Municipality.LA_ESTRELLA,
    "ciudad-del-rio": Municipality.MEDELLIN,
    "guayabal-las-villas": Municipality.MEDELLIN,
    "san-antonio-de-prado": Municipality.MEDELLIN,
    "robledo-pajarito": Municipality.MEDELLIN,
}
SKIPPED_ZONE_PREFIXES = ("rionegro",)  # outside the Aburrá Valley
SKIPPED_SLUG_WORDS = ("office", "renta")  # offices and rental-only buildings (Urbanity)
# Projects left out by name, so their zone needs no entry and new projects there still warn.
SKIPPED_SLUGS = {
    "turquesa",  # Tierra Firme, sold out: discarded by the owner on 2026-11-02
}

# Removed before the clean text. The site has no <header>, <nav> or <footer> tags, so the
# chrome goes by id. Construction progress changes monthly and the other projects' cards
# change on every request: either would make the clean-text hash never repeat, and the
# cards also carry other projects' prices.
NOISE_SELECTORS = [
    "#header",
    "#footer",
    "#postfooter",
    ".contactos_barra",
    "#p_avances_tit",
    "#p_avances",
    "#p_otrosproyectos_tit",
    "#p_otrosproyectos",
]
# The dollar reference next to each price follows the exchange rate, so it changes on every
# business day and would make the clean-text hash never repeat. The same class also holds
# "Consultar precios y disponibilidad…", which stays: it tells the model there is no price.
USD_REFERENCE = re.compile(r"^\([\d.,]+ US\)\*?$")

# Media URLs, checked on the raw HTML of 2026-11-04 and 2026-12-08 (SPEC 14, step 1; see
# docs/scrapers/constructora-capital.md). Every large image is 1000 px wide and every
# gallery mini_ 350 px, though the page says neither.
MEDIA_POLICY = MediaPolicy(
    image_hosts=frozenset({"www.constructoracapital.com"}),
    tour_hosts=frozenset({MATTERPORT_HOST, "visualid-arq.com", "www.constructoracapital.com"}),
    image_width=1000,
    thumb_width=350,
    cover_from_og=True,
    upload_prefix=re.compile(r"^\d+_"),
)
MEDIA_SELECTORS = MediaSelectors(
    # The mini_ is in the link's background-image; its numeric prefix can differ from the
    # large file's, so it is read, never built from the name.
    gallery='#p_imagenes a[rel^="shadowbox[galeria"]',
    unit_blocks=css_blocks("#p_plantas .planta"),
    unit_plan='a[rel^="shadowbox[planta"]',
    unit_tour=".planta_r360 a[href]",
    unit_name="p.destacado.torre",
    # Repeats every block's tour; the domain keeps those on their unit type only.
    project_tours="#p_recorridos_360 a[href]",
    videos="#p_videos iframe[src], #p_video_ultimo_avance iframe[src]",
)

# The page's header block: type, zone, the project's "Desde" and the sales line.
LANDING = "#p_landing .resumen"
FROM_PRICE = re.compile(r"Desde\s*\$\s*([\d.,]+)", re.IGNORECASE)
SOLD_OUT = re.compile(r"totalmente\s+vendid", re.IGNORECASE)


class ConstructoraCapitalSite:
    """DeveloperSite for constructoracapital.com, Medellín listing (checked on 2026-11-02)."""

    slug = "constructora-capital"
    name = "Constructora Capital"
    website_url = BASE_URL
    listing_url = f"{BASE_URL}/proyectos/1/medellin-y-alrededores"

    def next_listing_url(self, listing_html: str) -> str | None:
        """Always None: the Medellín listing has every card on one page."""
        return None

    def project_urls(self, listing_html: str) -> list[str]:
        """Absolute project URLs of the listing cards in the zone table.

        Skips Rionegro zones, projects skipped by name, offices and rental-only slugs.
        Any other zone not in CAPITAL_ZONES is skipped with a warning, so it can be added.
        """
        soup = BeautifulSoup(listing_html, "html.parser")
        urls: list[str] = []
        for link in soup.select("ul.grid_proyectos > li a[href]"):
            href = link.get("href")
            if not isinstance(href, str):
                continue
            match = PROJECT_PATH.match(href)
            if match is None or not _in_scope(match.group(1), match.group(3)):
                continue
            url = urljoin(f"{BASE_URL}/", href)
            if url not in urls:
                urls.append(url)
        return urls

    def parse_project(self, page: FetchedPage) -> ParsedProjectPage | None:
        """Canonical URL, municipality, slug, location and clean text of a project page.

        Returns None when the canonical URL is not a Medellín-listing project page in the
        zone table, or is an office or rental-only project. The slug gets SLUG_PREFIX;
        the project name the user sees comes from the extraction, not from the slug.

        Raises:
            PageParseError: if the canonical link is missing, or the page's coordinates
                fall outside the Aburrá Valley. A page with no map link is not an error:
                its location is None.
        """
        soup = BeautifulSoup(page.html, "html.parser")
        canonical = soup.select_one('link[rel="canonical"]')
        canonical_url = canonical.get("href") if canonical else None
        if not isinstance(canonical_url, str):
            raise PageParseError(f"no canonical link in {page.url}")

        parsed = urlparse(canonical_url)
        match = PROJECT_PATH.match(parsed.path)
        if parsed.hostname not in HOSTS or match is None:
            return None
        zone, page_slug = match.group(1), match.group(3)
        if not _in_scope(zone, page_slug):
            return None
        slug = f"{SLUG_PREFIX}{page_slug}"

        # Location and media before the clean text, which removes the links from the soup;
        # media also before the noise, which holds the latest construction progress video.
        location = _location(soup, slug, canonical_url)
        media = _media(soup, canonical_url)
        sale_status, from_price = _sale(soup, canonical_url)
        landing = soup.select_one("#p_landing")
        # The header carries the "VIS" label; the price footnote names VIS on every page.
        declared = housing_class(
            [*head_texts(soup), landing.get_text(" ", strip=True) if landing else ""]
        )
        whatsapp = whatsapp_number(link_hrefs(soup, f"{LANDING} a[href]"))
        for noise in soup.select(", ".join(NOISE_SELECTORS)):
            noise.decompose()
        for usd in soup.select(".enDolares"):
            if USD_REFERENCE.match(usd.get_text(strip=True)):
                usd.decompose()
        return ParsedProjectPage(
            canonical_url=canonical_url,
            municipality=CAPITAL_ZONES[zone],
            slug=slug,
            location=location,
            text=clean_text(soup),
            media=media,
            sale_status=sale_status,
            housing_class=declared,
            from_price_cop=from_price,
            whatsapp_number=whatsapp,
        )


def _in_scope(zone: str, slug: str) -> bool:
    if zone.startswith(SKIPPED_ZONE_PREFIXES) or slug in SKIPPED_SLUGS:
        return False
    if any(word in slug for word in SKIPPED_SLUG_WORDS):
        return False
    if zone not in CAPITAL_ZONES:
        logger.warning("unknown Capital zone %r (%s): skipped, add it to CAPITAL_ZONES", zone, slug)
        return False
    return True


def _sale(soup: BeautifulSoup, canonical_url: str) -> tuple[SaleStatus, int | None]:
    """The header's sale status and its "Desde" price, tied to no floor plan."""
    label = soup.select_one(f"{LANDING} p.precio")
    if label is None:
        logger.warning("no price label in the header of %s: did the site change?", canonical_url)
        return SaleStatus.UNKNOWN, None
    project_type = soup.select_one(f"{LANDING} .info h2")
    if project_type is not None and names_other_use(project_type.get_text(" ", strip=True)):
        return SaleStatus.NOT_HOUSING, None
    text = label.get_text(" ", strip=True)
    if SOLD_OUT.search(text):
        return SaleStatus.SOLD_OUT, None
    price = FROM_PRICE.search(text)
    digits = re.sub(r"\D", "", price.group(1)) if price else ""
    return SaleStatus.SELLING, valid_from_price(int(digits)) if digits else None


def _media(soup: BeautifulSoup, canonical_url: str) -> tuple[ProjectMedia, ...]:
    def rejected(url: str, reason: str) -> None:
        logger.info("media URL dropped at %s: %s (%s)", canonical_url, url, reason)

    return media_from_candidates(
        media_candidates(soup, f"{BASE_URL}/", MEDIA_SELECTORS),
        MEDIA_POLICY,
        index_images=images_indexable(soup),
        on_reject=rejected,
    )


def _location(soup: BeautifulSoup, slug: str, canonical_url: str) -> GeoPoint | None:
    try:
        return location_from_links(soup, slug)
    except DomainValidationError as error:
        raise PageParseError(f"{canonical_url}: {error}") from error
