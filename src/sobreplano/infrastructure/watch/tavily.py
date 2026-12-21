"""Tavily search (SPEC 15c): the fallback for what has no list, such as Mi Casa Milagro and the
cajas, and the way to find the minimum wage decree's number and its SIDN copy.

Four basic news searches a week, one credit each, out of the free plan's 1,000 a month. Only
results from .gov.co hosts and the cajas pass as items; the rest is dropped.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Literal, Self
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from sobreplano.domain.errors import WatchSourceError
from sobreplano.domain.watch import (
    ItemKind,
    SourceResult,
    WatchItem,
    WatchMode,
    WatchRequest,
    excerpt,
    parse_norm_heading,
)

SEARCH_URL = "https://api.tavily.com/search"
TIMEOUT_SECONDS = 30.0
MAX_RESULTS = 10
SOURCE = "tavily"
BOGOTA = ZoneInfo("America/Bogota")
# Hosts whose results may become items: the State and the cajas of the Aburrá Valley.
ALLOWED_SUFFIXES = (".gov.co",)
ALLOWED_HOSTS = frozenset(
    {
        "comfama.com",
        "www.comfama.com",
        "comfenalcoantioquia.com.co",
        "www.comfenalcoantioquia.com.co",
    }
)
WEEKLY_QUERIES = (
    "Mi Casa Milagro",
    "subsidio de vivienda caja de compensación Antioquia",
    "decreto vivienda de interés social",
    "salario mínimo decreto",
)


class _Tavily(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class TavilyResult(_Tavily):
    """A search result: title, URL, an excerpt and, for news, the publication date."""

    title: str
    url: str
    content: str = ""
    published_date: str | None = None

    def published_on(self) -> date | None:
        """The publication day in Bogotá, from Tavily's RFC 1123 or ISO date; None if absent."""
        if not self.published_date:
            return None
        try:
            moment = parsedate_to_datetime(self.published_date)
        except (TypeError, ValueError):
            try:
                moment = datetime.fromisoformat(self.published_date)
            except ValueError:
                return None
        return moment.astimezone(BOGOTA).date() if moment.tzinfo else moment.date()


class _Answer(_Tavily):
    results: list[TavilyResult]


@dataclass(frozen=True)
class TavilyQuery:
    """One search: its text, its topic, and the domains it is restricted to, if any."""

    query: str
    topic: Literal["news", "general"] = "news"
    include_domains: tuple[str, ...] = ()


class TavilyClient:
    """POST client for Tavily's search, with the key as a bearer token. Never logs the key."""

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        if not api_key:
            raise WatchSourceError("TAVILY_API_KEY is not set")
        self._client = httpx.Client(
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_SECONDS,
        )
        self.credits = 0

    def search(
        self, query: TavilyQuery, since: date | None, until: date | None = None
    ) -> list[TavilyResult]:
        """A basic search for results published from since to until; None leaves a side open.

        Raises:
            WatchSourceError: on a network error, a non-200 status or an unexpected answer.
        """
        body: dict[str, Any] = {
            "query": query.query,
            "topic": query.topic,
            "search_depth": "basic",
            "max_results": MAX_RESULTS,
        }
        if since is not None:
            body["start_date"] = since.isoformat()
        if until is not None:
            body["end_date"] = until.isoformat()
        if query.include_domains:
            body["include_domains"] = list(query.include_domains)
        try:
            response = self._client.post(SEARCH_URL, json=body)
        except httpx.HTTPError as error:
            raise WatchSourceError(f"tavily: {type(error).__name__}") from error
        if response.status_code != 200:
            raise WatchSourceError(f"tavily: HTTP {response.status_code}")
        self.credits += 1
        try:
            return _Answer.model_validate_json(response.content).results
        except ValidationError as error:
            raise WatchSourceError(f"tavily: unexpected answer: {error}") from error

    def close(self) -> None:
        """Close the HTTP client."""
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class TavilySource:
    """The weekly searches; only results from the State and the cajas become items."""

    name = SOURCE

    def __init__(self, client: TavilyClient, queries: Sequence[str] = WEEKLY_QUERIES) -> None:
        self._client = client
        self._queries = [TavilyQuery(query) for query in queries]

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Weekly runs only."""
        return WatchMode.WEEKLY in modes

    def collect(self, request: WatchRequest) -> SourceResult:
        """Every query, for results published from request.since (at most a week back).

        Raises:
            WatchSourceError: if a search fails.
        """
        start = self._client.credits
        since = request.since
        if request.until is None:
            # The free plan is spent per search, not per day: a late run still reads a week.
            since = max(since, request.today - timedelta(days=7))
        items: dict[str, WatchItem] = {}
        dropped = 0
        for query in self._queries:
            for result in self._client.search(query, since, request.until):
                if not allowed_host(result.url):
                    dropped += 1
                    continue
                item = _item(result)
                items.setdefault(item.external_id, item)
        return SourceResult(
            items=list(items.values()),
            notes=[f"tavily: {len(items)} kept, {dropped} dropped (not .gov.co or a caja)"],
            credits=self._client.credits - start,
        )


def allowed_host(url: str) -> bool:
    """Whether a result's host is a .gov.co one or a caja's."""
    host = (urlsplit(url).hostname or "").lower()
    return host.endswith(ALLOWED_SUFFIXES) or host in ALLOWED_HOSTS


def _item(result: TavilyResult) -> WatchItem:
    title = " ".join(result.title.split())[:300] or result.url
    # A page whose title names a norm ("Decreto 159 de 2026") is that norm, so its key is the
    # one the lists would give it and it gets one issue.
    parsed = parse_norm_heading(title)
    return WatchItem(
        source=SOURCE,
        external_id=hashlib.sha256(result.url.encode("utf-8")).hexdigest()[:16],
        kind=parsed[0] if parsed else ItemKind.NEWS,
        title=title,
        url=result.url,
        number=parsed[1] if parsed else None,
        issued_on=result.published_on(),
        entity=urlsplit(result.url).hostname,
        excerpt=excerpt([result.content]),
        year=parsed[2] if parsed else None,
    )
