"""Project coordinates from a page's map links, short links included, or set by hand."""

import logging
import re
from collections.abc import Mapping
from typing import Protocol
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from sobreplano.domain.catalog import GeoPoint
from sobreplano.domain.errors import DomainValidationError, FetchError
from sobreplano.infrastructure.scraping.manual_locations import manual_locations

logger = logging.getLogger(__name__)

_NUMBER = r"(-?\d+(?:\.\d+)?)"
_SEPARATOR = r"(?:,|\+|%2C)"
# Latitude first in every pattern:
#   google.com/maps/dir//6.3296009,-75.5595542/@...        (Londoño Gómez)
#   google.com.co/maps/place/6.1719777+-75.5941694/@...     (Constructora Capital)
GOOGLE = re.compile(rf"google\.[a-z.]+/maps/(?:dir/|place)/{_NUMBER}{_SEPARATOR}{_NUMBER}")
#   waze.com/...?...to=ll.6.3296009%2C-75.5595542           (Londoño Gómez, Drupal site)
#   ul.waze.com/ul?place=...&ll=6.32958250%2C-75.55959610   (Londoño Gómez, since 2026-11)
WAZE = re.compile(rf"waze\.com/\S*?[?&](?:to=ll\.|ll=){_NUMBER}{_SEPARATOR}{_NUMBER}")
# A bare "6.1719777,-75.5941694" inside a map URL (embeds, "@lat,lon"). Four decimals at
# least, so a price or an area never reads as a coordinate.
LOOSE = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{4,})\s*(?:,|%2C)\s*(-?\d{1,3}\.\d{4,})(?![\d.])")


# The place itself in a full Google Maps URL. Its "@lat,lon" is only the centre of the view,
# about 285 m away in the pages checked on 2026-12-21, so that one comes last.
_PLACE = re.compile(rf"!3d{_NUMBER}!4d{_NUMBER}")
_VIEW = re.compile(rf"/@{_NUMBER},{_NUMBER}")
SHORT_MAP_HOST = "maps.app.goo.gl"


def location_from_links(
    soup: BeautifulSoup,
    slug: str,
    manual: Mapping[str, GeoPoint] | None = None,
) -> GeoPoint | None:
    """The point set by hand for slug, else the first one in the page's map links, else None.

    Tries Google Maps links, then Waze links with coordinates, then a bare lat,lon inside
    any link or iframe URL that mentions "map". manual defaults to data/locations.yaml, and
    a page never overrides it (SPEC 16). Waze links that carry only a place id and Google's
    short links have no coordinates (see short_map_link).

    Raises:
        DomainValidationError: if the coordinates found fall outside the Aburrá Valley.
    """
    by_hand = (manual_locations() if manual is None else manual).get(slug)
    if by_hand is not None:
        return by_hand
    urls = [
        value
        for tag in soup.select("a[href], iframe[src]")
        for value in (tag.get("href"), tag.get("src"))
        if isinstance(value, str)
    ]
    for pattern, candidates in (
        (GOOGLE, urls),
        (WAZE, urls),
        (LOOSE, [url for url in urls if "map" in url.casefold()]),
    ):
        for url in candidates:
            match = pattern.search(url)
            if match:
                return GeoPoint(lat=float(match.group(1)), lon=float(match.group(2)))
    return None


def short_map_link(soup: BeautifulSoup) -> str | None:
    """The page's first https://maps.app.goo.gl/ link, or None."""
    for link in soup.select("a[href]"):
        href = link.get("href")
        if isinstance(href, str) and href.startswith(f"https://{SHORT_MAP_HOST}/"):
            return href
    return None


def point_from_map_url(url: str) -> GeoPoint | None:
    """The point of a full https://www.google.com/maps URL, or None.

    The place (!3d!4d) first, then /place/lat+lon, then the centre of the view (@lat,lon).

    Raises:
        DomainValidationError: if the point falls outside the Aburrá Valley.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != "www.google.com":
        return None
    if not parts.path.startswith("/maps"):
        return None
    for pattern in (_PLACE, GOOGLE, _VIEW):
        match = pattern.search(url)
        if match:
            return GeoPoint(lat=float(match.group(1)), lon=float(match.group(2)))
    return None


class RedirectReader(Protocol):
    """Reads where a URL redirects without going there (HttpFetcher)."""

    def redirect_target(self, url: str) -> str | None: ...  # FetchError


class ShortMapLinks:
    """MapLinkResolver for Google's short links: one request, and never one to Google Maps."""

    def __init__(self, reader: RedirectReader) -> None:
        self._reader = reader

    def resolve(self, url: str) -> GeoPoint | None:
        """The point a short link leads to; None, with a warning, if there is no usable one."""
        try:
            target = self._reader.redirect_target(url)
            point = point_from_map_url(target) if target is not None else None
        except (FetchError, DomainValidationError, ValueError) as error:
            logger.warning("map link %s not used: %s", url, error)
            return None
        if point is None:
            logger.warning("map link %s does not lead to a point on www.google.com/maps", url)
        return point
