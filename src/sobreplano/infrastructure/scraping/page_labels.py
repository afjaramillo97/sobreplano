"""Fixed labels of a project page: VIS or VIP, the sales WhatsApp, and what is not housing."""

import re
from collections.abc import Iterable
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from sobreplano.domain.catalog import HousingClass

_NO_VIS = re.compile(r"\bno\s+(?:es\s+)?(?:una?\s+)?(?:vivienda\s+)?VIS\b", re.IGNORECASE)
_VIS = re.compile(r"\bVIS\b|inter[eé]s\s+social\b", re.IGNORECASE)
# "VIP" alone can be a "zona VIP": it counts next to VIS or to a housing word.
_VIP = re.compile(
    r"\bVIS\s*(?:y|/|o|,)\s*VIP\b|\bVIP\s*(?:y|/|o|,)\s*VIS\b"
    r"|\b(?:viviendas?|apartamentos?|proyectos?)\s+VIP\b|inter[eé]s\s+prioritario\b",
    re.IGNORECASE,
)
_NOT_HOUSING = re.compile(
    r"\b(?:oficinas?|consultorios?|lotes?|locales\s+comerciales|bodegas?|hotel)\b", re.IGNORECASE
)
_WHATSAPP_HOSTS = frozenset({"api.whatsapp.com", "wa.me", "www.wa.me"})
_PHONE = re.compile(r"[0-9]{10,15}")


def head_texts(soup: BeautifulSoup) -> list[str]:
    """The page's title and meta description, the ones it has."""
    description = soup.select_one('meta[name="description"]')
    content = description.get("content") if description else None
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    return [text for text in (title, content if isinstance(content, str) else "") if text]


def housing_class(texts: Iterable[str]) -> HousingClass:
    """What the title, description and header declare; UNKNOWN when they say nothing.

    Never pass the page's body: Capital explains VIS prices in a footnote of every page.
    """
    text = "\n".join(texts)
    if _NO_VIS.search(text):
        return HousingClass.NO_VIS
    vip = _VIP.search(text) is not None
    # Without the VIP matches, so "interés prioritario" alone is not also VIS.
    vis = _VIS.search(text) is not None
    if vis and vip:
        return HousingClass.VIS_VIP
    if vip:
        return HousingClass.VIP
    return HousingClass.VIS if vis else HousingClass.UNKNOWN


def names_other_use(text: str) -> bool:
    """Whether a type label or title names offices, lots or another use that is not housing."""
    return _NOT_HOUSING.search(text) is not None


def whatsapp_number(hrefs: Iterable[str]) -> str | None:
    """The first WhatsApp number of these links: 10 to 15 digits, with the country code."""
    for href in hrefs:
        try:
            parts = urlsplit(href)
        except ValueError:
            continue
        if parts.hostname not in _WHATSAPP_HOSTS:
            continue
        if parts.hostname == "api.whatsapp.com":
            number = next(iter(parse_qs(parts.query).get("phone", [])), "")
        else:
            number = parts.path.strip("/")
        number = number.strip().removeprefix("+")
        if _PHONE.fullmatch(number):
            return number
    return None


def link_hrefs(soup: BeautifulSoup, selector: str) -> list[str]:
    """The href of every link the selector finds, in page order."""
    hrefs = (link.get("href") for link in soup.select(selector))
    return [href for href in hrefs if isinstance(href, str)]
