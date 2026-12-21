"""The minimum wage decree (SPEC 15c, step 6): find its number, read its amount twice.

The number comes from what the run found (a decree about "salario mínimo") and from a Tavily
news search. The amount is read from the Diario Oficial page the SIDN of the Rama Judicial
hosts, and again from Cancillería's normograma (only the amount, never its text). Función
Pública is not used: it never loaded the 2026 decree. See docs/regulations.md ("The minimum
wage decree").
"""

import unicodedata
from collections.abc import Callable, Sequence
from typing import Protocol
from urllib.parse import quote

from bs4 import BeautifulSoup

from sobreplano.domain.errors import FetchError, SourceCheckError
from sobreplano.domain.scraping import FetchedFile, FetchedPage
from sobreplano.domain.watch import (
    ItemKind,
    WageFinding,
    WatchItem,
    WatchRequest,
    decree_section,
    read_minimum_wage,
    wage_decree_numbers,
)
from sobreplano.infrastructure.regulations.source_text import SourceFormat, source_text
from sobreplano.infrastructure.watch.tavily import TavilyClient, TavilyQuery

SIDN_DECREES = "https://sidn.ramajudicial.gov.co/SIDN/NORMATIVA/TEXTOS_COMPLETOS/5_DECRETOS"
SIDN_HOST = "sidn.ramajudicial.gov.co"
CANCILLERIA_DOCS = "https://cancilleria.gov.co/normograma/compilacion/docs"
MAX_DECREES = 3  # per run: the wage year rarely has more than two (2026 had 1469 and 0159)


class WageFetcher(Protocol):
    """What the finder needs from an HTTP fetcher (robots.txt and the pause are its job)."""

    def fetch(self, url: str) -> FetchedPage: ...  # FetchError
    def fetch_file(self, url: str) -> FetchedFile: ...  # FetchError


class SidnWageFinder:
    """WageFinder over the SIDN (official text) and Cancillería (check), with Tavily."""

    def __init__(
        self,
        fetcher: WageFetcher,
        tavily: TavilyClient | None,
        pdf_text: Callable[[bytes], str | None] | None = None,
    ) -> None:
        # pdf_text is injectable so tests need no real PDF.
        self._fetcher = fetcher
        self._tavily = tavily
        self._pdf_text = pdf_text or _pdf_text

    def find(
        self, year: int, items: Sequence[WatchItem], request: WatchRequest
    ) -> list[WageFinding]:
        """Decrees that may set year's wage, each read from the SIDN and from Cancillería.

        Raises:
            WatchSourceError: if the Tavily search fails.
        """
        numbers: dict[tuple[str, int], None] = {}
        for item in items:
            text = f"{item.title} {item.excerpt}"
            decree_year = item.norm_year
            if (
                item.kind is ItemKind.DECREE
                and item.number
                and decree_year in (year - 1, year)
                and "salario minimo" in _plain(text)
            ):
                numbers.setdefault((item.number.lstrip("0"), decree_year), None)
            for found in wage_decree_numbers(text, year):
                numbers.setdefault(found, None)
        if self._tavily is not None:
            query = TavilyQuery(f"decreto salario mínimo {year}")
            for result in self._tavily.search(query, request.since, request.until):
                for found in wage_decree_numbers(f"{result.title} {result.content}", year):
                    numbers.setdefault(found, None)
        findings = [self._read(year, n, y) for n, y in list(numbers)[:MAX_DECREES]]
        return [finding for finding in findings if finding is not None]

    def _read(self, year: int, number: str, decree_year: int) -> WageFinding | None:
        """Both readings of one decree, or None when its own text fixes no wage (a decree that
        only mentions it, such as the transport allowance printed on the same page)."""
        official_url, official_text, problem = self._sidn(number, decree_year)
        check_url = f"{CANCILLERIA_DOCS}/decreto_{number.zfill(4)}_{decree_year}.htm"
        check_text = self._html(check_url)
        if check_text is None:
            problem = problem or "Cancillería no tiene el decreto"
        amount = check_amount = None
        if official_text:
            amount = read_minimum_wage(decree_section(official_text, number, decree_year), year)
        if check_text:
            check_amount = read_minimum_wage(decree_section(check_text, number, decree_year), year)
        if amount is None and check_amount is None and official_text and check_text:
            return None
        return WageFinding(
            year=year,
            number=number,
            decree_year=decree_year,
            amount=amount,
            check_amount=check_amount,
            official_url=official_url,
            check_url=check_url if check_text is not None else None,
            problem=problem,
        )

    def _sidn(self, number: str, decree_year: int) -> tuple[str | None, str | None, str | None]:
        folder = f"{SIDN_DECREES}/DECRETOS%20{decree_year}"
        names = dict.fromkeys([number.zfill(4), number])
        urls = [f"{folder}/{quote(f'Decreto {name} de {decree_year}.pdf')}" for name in names]
        for url in urls + self._sidn_search(number, decree_year):
            text = self._pdf(url)
            if text is not None:
                return url, text, None
        return None, None, "el SIDN no tiene el decreto"

    def _sidn_search(self, number: str, decree_year: int) -> list[str]:
        # The SIDN names files unevenly ("Decreto 1572 de 2024.pdf" is a 404): search it.
        if self._tavily is None:
            return []
        query = TavilyQuery(
            f"Decreto {number} de {decree_year} salario mínimo",
            topic="general",
            include_domains=(SIDN_HOST,),
        )
        try:
            results = self._tavily.search(query, since=None, until=None)
        except Exception:
            return []
        wanted = (f"%20{number.zfill(4)}%20", f"%20{number}%20", f" {number} ")
        return [
            r.url
            for r in results
            if r.url.lower().endswith(".pdf") and any(part in r.url for part in wanted)
        ][:2]

    def _pdf(self, url: str) -> str | None:
        try:
            fetched = self._fetcher.fetch_file(url)
        except FetchError:
            return None
        if fetched.status != 200 or not fetched.content.startswith(b"%PDF"):
            return None
        return self._pdf_text(fetched.content)

    def _html(self, url: str) -> str | None:
        try:
            fetched = self._fetcher.fetch(url)
        except FetchError:
            return None
        if fetched.status != 200:
            return None
        soup = BeautifulSoup(fetched.html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text(" ")


def _pdf_text(content: bytes) -> str | None:
    try:
        return source_text(content, SourceFormat.PDF)
    except SourceCheckError:
        return None


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))
