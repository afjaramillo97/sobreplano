"""Unit tests for the corpus watch sources, with recorded answers and no network (SPEC 15c)."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from sobreplano.domain.errors import FetchError, WatchSourceError
from sobreplano.domain.scraping import FetchedFile, FetchedPage
from sobreplano.domain.watch import ItemKind, WatchMode, WatchRequest, watch_key
from sobreplano.infrastructure.regulations.corpus_files import load_corpus
from sobreplano.infrastructure.watch.check import CheckSource, corpus_norm_ids
from sobreplano.infrastructure.watch.croma import CromaClient, CromaSource, funcion_publica_id
from sobreplano.infrastructure.watch.minvivienda import (
    MinViviendaConsultasSource,
    MinViviendaNormativaSource,
)
from sobreplano.infrastructure.watch.pages import PageWatchSource, WatchedPage, main_text
from sobreplano.infrastructure.watch.tavily import TavilyClient, TavilySource, allowed_host

FIXTURES = Path(__file__).parent / "fixtures" / "watch"
CORPUS = Path(__file__).parents[2] / "fixtures" / "regulations" / "corpus"
WEEKLY = frozenset({WatchMode.WEEKLY})
DAILY = frozenset({WatchMode.DAILY})
TODAY = date(2026, 12, 21)


def _request(**changes: Any) -> WatchRequest:
    fields: dict[str, Any] = {"modes": WEEKLY, "today": TODAY, "since": date(2026, 12, 14)}
    fields.update(changes)
    return WatchRequest(**fields)


def _page(html: str, url: str = "https://example.gov.co/", status: int = 200) -> FetchedPage:
    return FetchedPage(url=url, status=status, html=html, fetched_at=datetime.now(UTC))


class FakeFetcher:
    """Serves fixed HTML by URL prefix and records what was asked."""

    def __init__(self, pages: dict[str, str], status: int = 200, failing: bool = False) -> None:
        self.pages = pages
        self.status = status
        self.failing = failing
        self.asked: list[str] = []

    def fetch(self, url: str) -> FetchedPage:
        self.asked.append(url)
        if self.failing:
            raise FetchError(f"GET {url} failed: ConnectTimeout")
        for prefix, html in self.pages.items():
            if url.startswith(prefix):
                return _page(html, url, self.status)
        return _page("<html></html>", url, 404)


# --- Croma -----------------------------------------------------------------------------------


def _croma(handler: Any) -> CromaClient:
    return CromaClient("croma_test_key", transport=httpx.MockTransport(handler))


def test_croma_search_becomes_items_and_skips_concepts() -> None:
    answer = json.loads((FIXTURES / "croma-search.json").read_text(encoding="utf-8"))
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer croma_test_key"
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=answer)

    with _croma(handler) as client:
        result = CromaSource(client, []).collect(_request(modes=DAILY))
    assert {item.title for item in result.items} == {"Decreto 1803 de 2026", "Decreto 1432 de 2026"}
    decree = next(i for i in result.items if i.title == "Decreto 1803 de 2026")
    assert decree.kind is ItemKind.DECREE
    assert decree.issued_on == date(2026, 11, 19)
    assert decree.url.startswith("https://www.funcionpublica.gov.co/")
    assert watch_key(decree) == "decreto-1803-2026"
    assert bodies == [
        {
            "query": "salario minimo",
            "document_type": "decreto",
            "issued_from": "2026-12-14",
            "page": 1,
            "per_page": 50,
        }
    ]
    assert result.credits == 1
    assert result.notes[0].startswith("croma as_of 2026-12-20")


def test_croma_weekly_searches_every_issuer() -> None:
    empty: dict[str, Any] = {
        "data": {"as_of": "2026-12-20T10:41:33Z", "results": [], "total_pages": 0}
    }
    entities: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        entities.append(json.loads(request.content).get("entity"))
        return httpx.Response(200, json=empty, headers={"x-cache": "HIT"})

    with _croma(handler) as client:
        result = CromaSource(client, []).collect(_request(until=date(2026, 12, 20)))
    assert entities == [
        "presidencia-de-la-republica",
        "ministerio-del-trabajo",
        "sector-vivienda",
        "fondo-nacional-de-vivienda",
        None,
    ]
    assert result.credits == 0  # cached answers cost nothing
    assert result.notes == ["croma as_of 2026-12-20T10:41:33+00:00"]


def test_a_weekly_croma_run_keeps_the_amendment_baselines() -> None:
    empty: dict[str, Any] = {
        "data": {"as_of": "2026-12-20T10:41:33Z", "results": [], "total_pages": 0}
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=empty)

    with _croma(handler) as client:
        result = CromaSource(client, []).collect(_request(known={"amendments:77216": "1,2"}))
    assert result.known == {"amendments:77216": "1,2"}


def test_croma_monthly_keeps_a_baseline_then_reports_new_amendments() -> None:
    norm = json.loads((FIXTURES / "croma-norm-1077.json").read_text(encoding="utf-8"))
    empty: dict[str, Any] = {
        "data": {"as_of": "2026-12-20T10:41:33Z", "results": [], "total_pages": 0}
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=norm if request.url.path.endswith("/norm/v1") else empty)

    monthly = frozenset({WatchMode.WEEKLY, WatchMode.MONTHLY})
    with _croma(handler) as client:
        source = CromaSource(client, [("decreto-1077-2015", "77216")])
        first = source.collect(_request(modes=monthly))
        assert first.items == []
        assert "baseline" in " ".join(first.notes)
        known = dict(first.known)
        decreto_406 = norm["data"]["norm"]["amendments"][0]["norm_id"]
        ids = known["amendments:77216"].split(",")
        known["amendments:77216"] = ",".join(i for i in ids if i != decreto_406)
        second = source.collect(_request(modes=monthly, known=known))
    [item] = second.items
    assert item.kind is ItemKind.REVIEW
    assert "Decreto 406 de 2025" in item.title
    assert item.excerpt.count("Decreto 406 de 2025") == 2  # art. 1 and art. 2, one item
    assert "decreto-1077-2015" in item.excerpt


def test_croma_errors_carry_the_code_not_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        error = {"error": {"type": "billing_error", "code": "plan_limit_reached"}}
        return httpx.Response(402, json=error)

    with _croma(handler) as client, pytest.raises(WatchSourceError) as raised:
        CromaSource(client, []).collect(_request(modes=DAILY))
    assert "402 plan_limit_reached" in str(raised.value)
    assert "croma_test_key" not in str(raised.value)


def test_croma_needs_a_key() -> None:
    with pytest.raises(WatchSourceError, match="CROMA_API_KEY"):
        CromaClient("")


def test_funcion_publica_id() -> None:
    url = "https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=77216"
    assert funcion_publica_id(url) == "77216"
    assert funcion_publica_id("https://www.minvivienda.gov.co/x.pdf") is None


# --- MinVivienda -----------------------------------------------------------------------------


def _list_html() -> str:
    return (FIXTURES / "minvivienda-normativa.html").read_text(encoding="utf-8")


def test_minvivienda_rows_become_items_by_publication_date() -> None:
    fetcher = FakeFetcher({"https://www.minvivienda.gov.co/normativa": _list_html()})
    source = MinViviendaNormativaSource(fetcher, types=["Resolución"])
    result = source.collect(_request(since=date(2026, 12, 16)))
    titles = [item.title for item in result.items]
    # 1058 (18 Dec) and 0952, dated the 15th but published the 17th; 1049 was published the 15th.
    assert titles == ["Resolución 1058 - 2026", "Resolución 0952 - 2026"]
    first = result.items[0]
    assert first.number == "1058"
    assert first.issued_on == date(2026, 12, 18)
    assert first.entity == "Fonvivienda"
    assert first.url == "https://www.minvivienda.gov.co/sites/default/files/normativa/1058-2026.pdf"
    assert first.excerpt.startswith("Por la cual se modifica parcialmente la Resolución No. 1311")
    # The decree of September is far older than since: the walk stops on the first page.
    assert fetcher.asked == ["https://www.minvivienda.gov.co/normativa?tipo=Resoluci%C3%B3n&page=0"]


def test_minvivienda_backtest_window() -> None:
    fetcher = FakeFetcher({"https://www.minvivienda.gov.co/normativa": _list_html()})
    source = MinViviendaNormativaSource(fetcher, types=["Decreto"])
    result = source.collect(_request(since=date(2026, 9, 1), until=date(2026, 9, 30)))
    assert [item.title for item in result.items] == ["Decreto 1448 - 2026"]


def test_minvivienda_without_rows_is_a_source_error() -> None:
    fetcher = FakeFetcher({"https://www.minvivienda.gov.co/normativa": "<html><body/></html>"})
    with pytest.raises(WatchSourceError, match="markup"):
        MinViviendaNormativaSource(fetcher, types=["Decreto"]).collect(_request())


def test_minvivienda_fetch_error_is_a_source_error() -> None:
    with pytest.raises(WatchSourceError, match="ConnectTimeout"):
        MinViviendaNormativaSource(FakeFetcher({}, failing=True)).collect(_request())


def test_minvivienda_runs_weekly_only() -> None:
    source = MinViviendaNormativaSource(FakeFetcher({}))
    assert source.runs_in(WEEKLY)
    assert not source.runs_in(DAILY)


# --- Fixed pages -----------------------------------------------------------------------------

CAJA = WatchedPage(
    slug="caja",
    title="Caja, subsidio de vivienda",
    url="https://www.caja.com.co/subsidio",
    selector="main",
    volatile=(r"^z7_\w+$",),
    modes=frozenset({WatchMode.WEEKLY, WatchMode.DAILY}),
)


def _caja_html(cap: str, updated: str = "18 de diciembre de 2026") -> str:
    return (
        "<html><body><nav><a href='/'>Inicio</a></nav><main><div>Z7_5Q541OG04HQF806R4I55I41CJ7"
        f"</div><h2>Subsidio de vivienda</h2><p>Tope: {cap} SMMLV</p><ul><li>Requisitos</li>"
        f"</ul><p>Última actualización {updated}</p><script>var x = 1;</script></main>"
        "</body></html>"
    )


def test_a_page_keeps_a_baseline_then_reports_its_diff() -> None:
    fetcher = FakeFetcher({CAJA.url: _caja_html("30")})
    source = PageWatchSource(fetcher, CAJA)
    first = source.collect(_request())
    assert first.items == []
    assert first.known["text"] == "Subsidio de vivienda\nTope: 30 SMMLV\nRequisitos"

    fetcher.pages[CAJA.url] = _caja_html("30", updated="21 de diciembre de 2026")
    assert source.collect(_request(known=first.known)).items == []

    fetcher.pages[CAJA.url] = _caja_html("20")
    [item] = source.collect(_request(known=first.known)).items
    assert item.kind is ItemKind.PAGE
    assert item.source == "page:caja"
    assert item.excerpt == "+ Tope: 20 SMMLV\n- Tope: 30 SMMLV"
    assert item.title == "Caja, subsidio de vivienda: la página cambió"


def test_a_list_page_gives_one_line_per_row() -> None:
    html = (
        "<div class='region-content'><table><tr><th>Título</th><th>Fecha</th></tr>"
        "<tr><td>Proyecto de decreto del tope VIS</td><td>2026-01-09</td></tr></table></div>"
    )
    assert main_text(html, ".region-content table tr") == (
        "Título Fecha\nProyecto de decreto del tope VIS 2026-01-09"
    )


def test_a_page_whose_selector_matches_nothing_is_a_source_error() -> None:
    fetcher = FakeFetcher({CAJA.url: "<html><body><div>otra cosa</div></body></html>"})
    with pytest.raises(WatchSourceError, match="matched nothing"):
        PageWatchSource(fetcher, CAJA).collect(_request())


def test_a_page_answering_403_is_a_source_error() -> None:
    fetcher = FakeFetcher({CAJA.url: _caja_html("30")}, status=403)
    with pytest.raises(WatchSourceError, match="HTTP 403"):
        PageWatchSource(fetcher, CAJA).collect(_request())


def test_a_page_runs_in_its_modes() -> None:
    source = PageWatchSource(FakeFetcher({}), CAJA)
    assert source.name == "page:caja"
    assert source.runs_in(DAILY)
    assert not source.runs_in(frozenset({WatchMode.MONTHLY}))


# --- Tavily ----------------------------------------------------------------------------------


def test_tavily_keeps_only_the_state_and_the_cajas() -> None:
    answer = json.loads((FIXTURES / "tavily-news.json").read_text(encoding="utf-8"))
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer tvly-test"
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=answer)

    with TavilyClient("tvly-test", transport=httpx.MockTransport(handler)) as client:
        result = TavilySource(client, ["Mi Casa Milagro"]).collect(
            _request(since=date(2026, 11, 1))
        )
    [item] = result.items  # the law firm's note is dropped
    # Its title names a norm, so it is that norm, with the key the lists would give it.
    assert item.kind is ItemKind.CIRCULAR
    assert watch_key(item) == "circular-7-2026"
    assert item.entity == "www.minvivienda.gov.co"
    assert item.issued_on == date(2026, 12, 1)
    assert bodies[0]["topic"] == "news"
    assert bodies[0]["search_depth"] == "basic"
    assert bodies[0]["start_date"] == "2026-12-14"  # at most a week back
    assert result.credits == 1
    assert "1 dropped" in result.notes[0]


def test_tavily_errors_are_source_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(432, json={"detail": {"error": "limit"}})

    with (
        TavilyClient("tvly-test", transport=httpx.MockTransport(handler)) as client,
        pytest.raises(WatchSourceError, match="HTTP 432"),
    ):
        TavilySource(client, ["x"]).collect(_request())


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://www.minvivienda.gov.co/x", True),
        ("https://sidn.ramajudicial.gov.co/x.pdf", True),
        ("https://www.comfama.com/vivienda", True),
        ("https://www.cuatrecasas.com/es/latam/laboral/art/salario-minimo-2026", False),
        ("https://gov.co.example.com/x", False),
    ],
)
def test_allowed_host(url: str, allowed: bool) -> None:
    assert allowed_host(url) is allowed


# --- The corpus's own sources ------------------------------------------------------------------


class FileFetcher:
    """Serves the same bytes for every official source, or a new version of one."""

    def __init__(self, changed: str | None = None) -> None:
        self.changed = changed

    def fetch_file(self, url: str) -> FetchedFile:
        content = b"<html><body><p>texto oficial</p></body></html>"
        if url == self.changed:
            content = b"<html><body><p>texto oficial modificado</p></body></html>"
        return FetchedFile(
            url=url,
            status=200,
            content=content,
            content_type="text/html",
            fetched_at=datetime.now(UTC),
        )


def test_check_keeps_a_baseline_then_reports_a_changed_source() -> None:
    first = CheckSource(FileFetcher(), CORPUS).collect(_request())
    assert first.items == []
    assert first.known
    changed = next(iter(first.known))
    second = CheckSource(FileFetcher(changed=changed), CORPUS).collect(_request(known=first.known))
    [item] = second.items
    assert item.kind is ItemKind.REVIEW
    assert item.url == changed
    assert "su fuente oficial cambió" in item.title


def test_check_reports_documents_due_for_review() -> None:
    result = CheckSource(FileFetcher(), CORPUS).collect(_request(today=date(2030, 1, 1)))
    assert result.items
    assert all("revisión pendiente" in item.title for item in result.items)


def test_corpus_norm_ids() -> None:
    pairs = corpus_norm_ids(load_corpus(CORPUS))
    assert all(norm_id.isdigit() for _, norm_id in pairs)


# --- MinVivienda consultations ---------------------------------------------------------------


def test_consultations_are_drafts_dated_by_publication() -> None:
    html = (FIXTURES / "minvivienda-consultas.html").read_text(encoding="utf-8")
    fetcher = FakeFetcher({"https://www.minvivienda.gov.co/participa/consulta-ciudadana": html})
    source = MinViviendaConsultasSource(fetcher)
    backtest = source.collect(_request(since=date(2025, 12, 1), until=date(2026, 8, 31)))
    [draft] = backtest.items
    assert draft.kind is ItemKind.DRAFT
    assert draft.issued_on == date(2026, 1, 10)
    assert draft.entity == "Viceministerio de Vivienda"
    assert draft.url.endswith("/consultas-publicas/tope-vis")
    assert "Comentarios hasta 2026-01-25." in draft.excerpt
    assert fetcher.asked == ["https://www.minvivienda.gov.co/participa/consulta-ciudadana"]
    weekly = source.collect(_request(since=date(2026, 11, 16)))
    assert [item.issued_on for item in weekly.items] == [date(2026, 11, 20)]
