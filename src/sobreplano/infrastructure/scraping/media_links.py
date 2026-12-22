"""Media URL candidates from a project page's links, images and iframes; the soup is not changed.

Only URLs are read, from HTML the scraper already downloaded: no image is ever requested.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from sobreplano.domain.media import Areas, ImageVariant, MediaCandidate, MediaKind

type BlockFinder = Callable[[BeautifulSoup], list[Tag]]

_CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+?)['\"]?\s*\)")
_SIZE_SUFFIX = re.compile(r"-(\d+)x\d+\.(?:jpe?g|png|webp|avif)$", re.IGNORECASE)
_SRCSET_WIDTH = re.compile(r"^(\d+)w$")
_NUMBER = r"(\d+(?:[.,]\d+)?)"
# "ÁREA TOTAL: 67.36 m2" (Capital), "Área total: 143.7 m²" and "51,70 m²" (Londoño Gómez).
TOTAL_AREA = re.compile(rf"[ÁA]rea\s+total\s*:?\s*{_NUMBER}", re.IGNORECASE)
# "ÁREA PRIVADA: 61.61 m2", "Área privada: 147.25 m²", "Área privada de 46m²".
PRIVATE_AREA = re.compile(rf"[ÁA]rea\s+privada\s*(?:de\s*)?:?\s*{_NUMBER}", re.IGNORECASE)
SOLD_LABEL = re.compile(r"(?:(?:completa|total)mente\s+)?vendid[oa]\.?", re.IGNORECASE)
_URL_ATTRIBUTES = ("src", "href", "srcset", "data-src", "content", "style")


@dataclass(frozen=True)
class MediaSelectors:
    """Where one site keeps its media. CSS selectors are relative to the page or the block."""

    gallery: str  # links whose href is a large gallery image, in page order
    unit_blocks: BlockFinder  # one element per unit type block, holding its area
    unit_plan: str  # inside a block: the link to the large floor plan
    unit_tour: str | None  # inside a block: the link to its own tour
    project_tours: str  # links or iframes of the project's tours
    videos: str  # iframes, links or images that carry a YouTube id
    # Inside a block: the elements that may hold its title; the first that is one is taken.
    unit_name: str | None = None
    # WordPress: with no other variant, use files named "{name}-{W}x{H}.{ext}" on the page.
    wordpress_sizes: bool = False


def css_blocks(selector: str) -> BlockFinder:
    """A BlockFinder that selects the unit type blocks with one CSS selector."""

    def find(soup: BeautifulSoup) -> list[Tag]:
        return soup.select(selector)

    return find


def media_candidates(
    soup: BeautifulSoup, base_url: str, selectors: MediaSelectors
) -> list[MediaCandidate]:
    """Every media URL candidate on the page, made absolute, in page order per kind.

    Reads the og:image, the gallery links with their small variants, each unit type
    block's floor plan and tour with the block's areas, the project's tours and its videos.
    Validation is the domain's (`media_from_candidates`); nothing here is trusted.
    """
    sizes = _sized_urls(soup, base_url) if selectors.wordpress_sizes else {}
    candidates: list[MediaCandidate] = []
    og = _og_image(soup, base_url)
    if og is not None:
        candidates.append(og)
    for link in soup.select(selectors.gallery):
        url = _absolute(link.get("href"), base_url)
        if url is not None:
            candidates.append(
                MediaCandidate(
                    kind=MediaKind.IMAGE, url=url, variants=_variants(link, url, base_url, sizes)
                )
            )
    for block in selectors.unit_blocks(soup):
        candidates.extend(_block_candidates(block, base_url, selectors, sizes))
    for element in soup.select(selectors.project_tours):
        url = _absolute(element.get("href") or element.get("src"), base_url)
        if url is not None:
            candidates.append(MediaCandidate(kind=MediaKind.TOUR, url=url))
    for element in soup.select(selectors.videos):
        url = _absolute(element.get("src") or element.get("href"), base_url)
        if url is not None:
            candidates.append(MediaCandidate(kind=MediaKind.VIDEO, url=url))
    return candidates


def images_indexable(soup: BeautifulSoup) -> bool:
    """False when `<meta name="robots">` says `noimageindex` or `none`."""
    for meta in soup.select('meta[name="robots" i]'):
        content = meta.get("content")
        tokens = {token.strip().lower() for token in str(content or "").split(",")}
        if tokens & {"noimageindex", "none"}:
            return False
    return True


def block_areas(text: str) -> Areas | None:
    """(total, private) area written in a unit type block, or None if it states neither."""
    total, private = TOTAL_AREA.search(text), PRIVATE_AREA.search(text)
    areas = (_decimal(total), _decimal(private))
    return None if areas == (None, None) else areas


def says_sold(text: str) -> bool:
    """Whether a label is the "Vendido" (or "Totalmente vendido") mark, and nothing else."""
    return SOLD_LABEL.fullmatch(text.strip()) is not None


def block_name(block: Tag, selector: str) -> str | None:
    """A unit type block's title: its first text that is neither the sold mark nor an area."""
    for element in block.select(selector):
        text = element.get_text(" ", strip=True)
        if text and not says_sold(text) and not text.casefold().startswith(("área", "area")):
            return text
    return None


def _block_candidates(
    block: Tag, base_url: str, selectors: MediaSelectors, sizes: dict[str, list[ImageVariant]]
) -> list[MediaCandidate]:
    areas = block_areas(block.get_text(" ", strip=True))
    if areas is None:
        return []
    found: list[MediaCandidate] = []
    name = block_name(block, selectors.unit_name) if selectors.unit_name else None
    plan = block.select_one(selectors.unit_plan)
    plan_url = _absolute(plan.get("href"), base_url) if plan else None
    if plan is not None and plan_url is not None:
        variants = _variants(plan, plan_url, base_url, sizes)
        found.append(
            MediaCandidate(
                kind=MediaKind.FLOOR_PLAN,
                url=plan_url,
                variants=variants,
                unit_areas=areas,
                unit_name=name,
            )
        )
    tour = block.select_one(selectors.unit_tour) if selectors.unit_tour else None
    tour_url = _absolute(tour.get("href"), base_url) if tour else None
    if tour_url is not None:
        found.append(
            MediaCandidate(kind=MediaKind.TOUR, url=tour_url, unit_areas=areas, unit_name=name)
        )
    return found


def _og_image(soup: BeautifulSoup, base_url: str) -> MediaCandidate | None:
    meta = soup.select_one('meta[property="og:image"]')
    url = _absolute(meta.get("content"), base_url) if meta else None
    if url is None:
        return None
    width_meta = soup.select_one('meta[property="og:image:width"]')
    width = _int(width_meta.get("content")) if width_meta else None
    return MediaCandidate(kind=MediaKind.IMAGE, url=url, width=width, is_og_image=True)


def _variants(
    link: Tag, url: str, base_url: str, sizes: dict[str, list[ImageVariant]]
) -> tuple[ImageVariant, ...]:
    """Small versions of the image a link points to, as the page publishes them.

    Capital puts its `mini_` in the link's background-image; WordPress puts sizes in the
    image's srcset; Elementor puts its crop in the image's src.
    """
    found: list[ImageVariant] = []
    style = link.get("style")
    for match in _CSS_URL.finditer(str(style or "")):
        _add(found, _absolute(match.group(1), base_url))
    for image in link.find_all("img"):
        for entry in str(image.get("srcset") or "").split(","):
            parts = entry.split()
            if parts:
                width = _SRCSET_WIDTH.match(parts[1]) if len(parts) > 1 else None
                _add(found, _absolute(parts[0], base_url), int(width.group(1)) if width else None)
        _add(found, _absolute(image.get("src"), base_url))
    if not found:
        found.extend(sizes.get(_stem(url), []))
    return tuple(variant for variant in found if variant.url != url)


def _add(found: list[ImageVariant], url: str | None, width: int | None = None) -> None:
    if url is None:
        return
    width = width or _suffix_width(url)
    for index, variant in enumerate(found):
        if variant.url == url:
            if variant.width is None and width is not None:
                found[index] = ImageVariant(url, width)
            return
    found.append(ImageVariant(url, width))


def _sized_urls(soup: BeautifulSoup, base_url: str) -> dict[str, list[ImageVariant]]:
    # WordPress names its sizes "{name}-{W}x{H}.{ext}" next to "{name}.{ext}".
    sized: dict[str, list[ImageVariant]] = {}
    for tag in soup.find_all(True):
        for attribute in _URL_ATTRIBUTES:
            value = tag.get(attribute)
            if not value:
                continue
            for token in re.split(r"[\s,()'\"]+", str(value)):
                url = _absolute(token, base_url) if _SIZE_SUFFIX.search(token) else None
                if url is None:
                    continue
                stem = _SIZE_SUFFIX.sub("", urlsplit(url).path)
                variants = sized.setdefault(stem, [])
                if all(v.url != url for v in variants):
                    variants.append(ImageVariant(url, _suffix_width(url)))
    return sized


def _stem(url: str) -> str:
    path = urlsplit(url).path
    return path.rsplit(".", 1)[0] if "." in path.rsplit("/", 1)[-1] else path


def _suffix_width(url: str) -> int | None:
    match = _SIZE_SUFFIX.search(urlsplit(url).path)
    return int(match.group(1)) if match else None


def _absolute(value: object, base_url: str) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return urljoin(base_url, value.strip())


def _decimal(match: re.Match[str] | None) -> Decimal | None:
    return Decimal(match.group(1).replace(",", ".")) if match else None


def _int(value: object) -> int | None:
    return int(value) if isinstance(value, str) and value.isdigit() else None
