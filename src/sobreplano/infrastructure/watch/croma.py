"""Croma's dataset of Función Pública's Gestor Normativo (SPEC 15c): new norms and amendments.

Croma is used to discover norms, never to take their text (docs/regulations.md). Every dataset
request costs one credit of the free plan's 1,500 a month; a cached or failed one costs none.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Self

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
)

BASE_URL = "https://api.croma.run"
TIMEOUT_SECONDS = 30.0
PER_PAGE = 50
MAX_PAGES = 4  # per search: 200 norms, far more than a week brings
STALE_AFTER = timedelta(days=7)  # an older as_of is reported (SPEC 15c, step 1)
SOURCE = "croma"
_FUNCION_PUBLICA_ID = re.compile(r"funcionpublica\.gov\.co/eva/gestornormativo/norma\.php\?i=(\d+)")
_KINDS = {
    "ley": ItemKind.LAW,
    "decreto": ItemKind.DECREE,
    "decreto-ley": ItemKind.DECREE,
    "resolucion": ItemKind.RESOLUTION,
    "circular": ItemKind.CIRCULAR,
    "circular-externa": ItemKind.CIRCULAR,
}


class _Croma(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class _Envelope(_Croma):
    data: dict[str, Any]


class CromaNorm(_Croma):
    """A norm as Croma's search gives it, without its text."""

    id: str
    title: str
    document_type_key: str
    number: str | None = None
    year: int | None = None
    entity: str | None = None
    entity_key: str | None = None
    summary: str | None = None
    issued_at: date | None = None
    official_url: str


class CromaSearchPage(_Croma):
    """One page of a search, with the date the dataset was last brought up to date."""

    as_of: datetime
    results: list[CromaNorm]
    total_pages: int
    total_is_exact: bool = True


class CromaAmendment(_Croma):
    """An entry of a norm's amendments[]: "Modificado por Decreto 1693 de 2016" and its id."""

    description: str
    norm_id: str | None = None


class CromaNormDetail(_Croma):
    """A norm read by id, for its amendments."""

    id: str
    title: str
    amendments: list[CromaAmendment] = []


@dataclass(frozen=True)
class CromaSearch:
    """One search the weekly or daily run makes: a body for norms-search."""

    label: str
    body: dict[str, Any]


class CromaClient:
    """POST client for Croma's API, with the key as a bearer token. Never logs the key."""

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        if not api_key:
            raise WatchSourceError("CROMA_API_KEY is not set")
        self._client = httpx.Client(
            base_url=BASE_URL,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_SECONDS,
        )
        self.credits = 0

    def search(self, body: dict[str, Any]) -> CromaSearchPage:
        """POST /co/funcion-publica/norms-search/v1.

        Raises:
            WatchSourceError: on a network error, a non-200 status or an unexpected answer.
        """
        data = self._post("/co/funcion-publica/norms-search/v1", body)
        try:
            return CromaSearchPage.model_validate(data)
        except ValidationError as error:
            raise WatchSourceError(f"croma search: unexpected answer: {error}") from error

    def norm(self, norm_id: str) -> CromaNormDetail | None:
        """POST /co/funcion-publica/norm/v1 for one norm, with as little text as allowed.

        Returns None when Croma has no record of it.

        Raises:
            WatchSourceError: as search.
        """
        data = self._post("/co/funcion-publica/norm/v1", {"norm_id": norm_id, "limit": 1})
        if not data.get("found"):
            return None
        try:
            return CromaNormDetail.model_validate(data.get("norm"))
        except ValidationError as error:
            raise WatchSourceError(f"croma norm {norm_id}: unexpected answer: {error}") from error

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post(path, json=body)
        except httpx.HTTPError as error:
            raise WatchSourceError(f"croma {path}: {type(error).__name__}") from error
        if response.status_code != 200:
            raise WatchSourceError(f"croma {path}: HTTP {response.status_code} {_error(response)}")
        if response.headers.get("x-cache", "").upper() != "HIT":
            self.credits += 1
        try:
            return _Envelope.model_validate_json(response.content).data
        except ValidationError as error:
            raise WatchSourceError(f"croma {path}: answer without data") from error

    def close(self) -> None:
        """Close the HTTP client."""
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _error(response: httpx.Response) -> str:
    # Croma's error envelope: {"error": {"type", "code", "message"}}. Only the code is kept.
    try:
        payload: Any = response.json()
        return str(payload["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return ""


# Searches of the weekly run: norms issued since the last run by the corpus's issuers. Croma
# matches entity from the start of its key; Función Pública files MinVivienda's decrees under
# "sector-vivienda-ciudad-y-territorio" (Decreto 1077 de 2015 is there). It had one of them
# from 2025 on (Decreto 960 de 2025) on 2026-12-20: MinVivienda's own list is the main source.
WEEKLY_SEARCHES = (
    CromaSearch("presidencia", {"entity": "presidencia-de-la-republica"}),
    CromaSearch("mintrabajo", {"entity": "ministerio-del-trabajo"}),
    CromaSearch("vivienda", {"entity": "sector-vivienda"}),
    CromaSearch("fonvivienda", {"entity": "fondo-nacional-de-vivienda"}),
    CromaSearch("salario", {"query": "salario minimo", "document_type": "decreto"}),
)
DAILY_SEARCHES = (CromaSearch("salario", {"query": "salario minimo", "document_type": "decreto"}),)


class CromaSource:
    """Norms issued since the last run (weekly, and the wage search daily) and, in the monthly
    run, new amendments of the corpus documents that Función Pública has."""

    name = SOURCE

    def __init__(self, client: CromaClient, corpus_norm_ids: Sequence[tuple[str, str]]) -> None:
        # corpus_norm_ids: (slug, Función Pública id) of each manifest document there.
        self._client = client
        self._corpus = list(corpus_norm_ids)

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Every run: the daily one only searches the wage decree."""
        return bool(modes)

    def collect(self, request: WatchRequest) -> SourceResult:
        """Search norms since request.since; in a monthly run, also compare amendments.

        Raises:
            WatchSourceError: if a request fails; nothing of this run is kept then.
        """
        start = self._client.credits
        searches = WEEKLY_SEARCHES if WatchMode.WEEKLY in request.modes else DAILY_SEARCHES
        items: dict[str, WatchItem] = {}
        notes: list[str] = []
        as_of: datetime | None = None
        for search in searches:
            norms, as_of = self._search(search, request)
            for norm in norms:
                item = _item(norm)
                if item is not None:
                    items.setdefault(item.external_id, item)
        if as_of is not None:
            notes.append(f"croma as_of {as_of.isoformat()}")
            if request.today - as_of.date() > STALE_AFTER:
                notes.append(f"croma is {(request.today - as_of.date()).days} days behind")
        # A weekly run keeps the amendment baselines the monthly one stored.
        known = dict(request.known)
        if WatchMode.MONTHLY in request.modes:
            amendments, fresh, amendment_notes = self._amendments(request)
            known.update(fresh)
            notes += amendment_notes
            for item in amendments:
                items.setdefault(item.external_id, item)
        return SourceResult(
            items=list(items.values()),
            known=known,
            notes=notes,
            credits=self._client.credits - start,
        )

    def _search(
        self, search: CromaSearch, request: WatchRequest
    ) -> tuple[list[CromaNorm], datetime | None]:
        found: list[CromaNorm] = []
        as_of: datetime | None = None
        dates = {"issued_from": request.since.isoformat()}
        if request.until is not None:
            dates["issued_to"] = request.until.isoformat()
        for page in range(1, MAX_PAGES + 1):
            body = {**search.body, **dates, "page": page}
            result = self._client.search({**body, "per_page": PER_PAGE})
            as_of = result.as_of
            found += result.results
            if page >= result.total_pages and result.total_is_exact:
                break
            if not result.results:
                break
        return found, as_of

    def _amendments(
        self, request: WatchRequest
    ) -> tuple[list[WatchItem], dict[str, str], list[str]]:
        items: list[WatchItem] = []
        known: dict[str, str] = {}
        notes: list[str] = []
        for slug, norm_id in self._corpus:
            detail = self._client.norm(norm_id)
            if detail is None:
                notes.append(f"croma has no record of {slug} ({norm_id})")
                continue
            ids = sorted({a.norm_id or a.description for a in detail.amendments})
            key = f"amendments:{norm_id}"
            known[key] = ",".join(ids)
            if key not in request.known:
                notes.append(f"croma amendments of {slug}: baseline of {len(ids)}")
                continue
            before = set(filter(None, request.known[key].split(",")))
            grouped: dict[str, list[str]] = {}
            for amendment in detail.amendments:
                grouped.setdefault(amendment.norm_id or amendment.description, []).append(
                    amendment.description
                )
            # One item per amending norm, even when it touches several articles.
            for amendment_id, descriptions in grouped.items():
                if amendment_id in before:
                    continue
                norm_url_id = amendment_id if amendment_id.isdigit() else norm_id
                items.append(
                    WatchItem(
                        source=SOURCE,
                        external_id=f"{norm_id}:amendment:{amendment_id}",
                        kind=ItemKind.REVIEW,
                        title=f"{detail.title}: {descriptions[0]}"[:300],
                        url=_norm_url(norm_url_id),
                        excerpt=excerpt([f"Documento del corpus: {slug}.", *descriptions]),
                    )
                )
        return items, known, notes


def _item(norm: CromaNorm) -> WatchItem | None:
    kind = _KINDS.get(norm.document_type_key)
    if kind is None:
        return None  # conceptos, sentencias, acuerdos: not what the corpus is made of
    return WatchItem(
        source=SOURCE,
        external_id=norm.id,
        kind=kind,
        title=norm.title,
        url=norm.official_url,
        number=norm.number,
        issued_on=norm.issued_at,
        entity=norm.entity,
        excerpt=excerpt([norm.summary]),
    )


def _norm_url(norm_id: str) -> str:
    return f"https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i={norm_id}"


def funcion_publica_id(url: str) -> str | None:
    """The Gestor Normativo id of a funcionpublica.gov.co norm URL (norma.php?i=…), or None."""
    match = _FUNCION_PUBLICA_ID.search(url)
    return match[1] if match else None
