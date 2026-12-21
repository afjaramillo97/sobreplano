"""Unit tests for the watch's actions: GitHub issues and PRs, the manifest row, the wage finder."""

import base64
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from sobreplano.domain.errors import FetchError, WatchActionError
from sobreplano.domain.scraping import FetchedFile, FetchedPage
from sobreplano.domain.watch import (
    Candidate,
    ChangeKind,
    ItemKind,
    Relevance,
    WageFinding,
    WatchItem,
    WatchMode,
    WatchRequest,
    classification,
)
from sobreplano.infrastructure.watch.github import (
    GitHubActions,
    issue_body,
    issue_title,
)
from sobreplano.infrastructure.watch.manifest_edit import add_wage_row
from sobreplano.infrastructure.watch.tavily import TavilyClient
from sobreplano.infrastructure.watch.wage import SidnWageFinder

REPO_MANIFEST = Path(__file__).parents[3] / "corpus" / "manifest.yaml"
TODAY = date(2026, 12, 30)
SIDN_2027 = (
    "https://sidn.ramajudicial.gov.co/SIDN/NORMATIVA/TEXTOS_COMPLETOS/5_DECRETOS/"
    "DECRETOS%202026/Decreto%201600%20de%202026.pdf"
)
FINDING = WageFinding(
    year=2027,
    number="1600",
    decree_year=2026,
    amount=2_000_000,
    check_amount=2_000_000,
    official_url=SIDN_2027,
    check_url="https://cancilleria.gov.co/normograma/compilacion/docs/decreto_1600_2026.htm",
)
ITEM = WatchItem(
    source="minvivienda",
    external_id="/normativa/decreto-0584-2025",
    kind=ItemKind.DECREE,
    title="Decreto 0584 - 2025",
    url="https://minvivienda.gov.co/sites/default/files/normativa/0584_2025.pdf",
    number="0584",
    issued_on=date(2025, 5, 28),
    entity="Viceministerio de Vivienda",
    excerpt="contra el hogar de la señora (at)alguien",
)
READING = classification(
    relevant=Relevance.YES,
    affects=["decreto-1077-2015"],
    change=ChangeKind.AMENDMENT,
    summary="Reescribe el artículo 2.1.9.1. Avisar a @alguien.",
    confidence=0.9,
    known_slugs=["decreto-1077-2015"],
)
CANDIDATE = Candidate(ITEM, "decreto-584-2025", ("minvivienda", "croma"), READING)


class FakeGitHub:
    """Records requests and answers like GitHub's REST API for the calls the bot makes."""

    def __init__(self, issues: list[list[dict[str, Any]]] | None = None, label: bool = True):
        self.issues = issues or [[]]
        self.label = label
        self.requests: list[tuple[str, str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = request.url.path.removeprefix("/repos/owner/repo")
        self.requests.append((request.method, path, body))
        assert request.headers["authorization"] == "Bearer github_pat_test"
        if request.method == "GET" and path == "/issues":
            page = int(request.url.params["page"])
            return httpx.Response(
                200, json=self.issues[page - 1] if page <= len(self.issues) else []
            )
        if request.method == "GET" and path == "/labels/corpus-watch":
            return httpx.Response(200 if self.label else 404, json={"name": "corpus-watch"})
        if request.method == "POST" and path in ("/issues", "/pulls"):
            return httpx.Response(
                201, json={"number": 7, "html_url": f"https://github.com/owner/repo{path}/7"}
            )
        if request.method == "GET" and path == "/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "abc123"}})
        if request.method == "GET" and path == "/contents/corpus/manifest.yaml":
            content = base64.b64encode(REPO_MANIFEST.read_bytes()).decode("ascii")
            return httpx.Response(200, json={"content": content, "sha": "file-sha"})
        return httpx.Response(201, json={})


def _actions(fake: FakeGitHub) -> GitHubActions:
    return GitHubActions(
        "github_pat_test",
        "owner/repo",
        TODAY,
        "openai:gpt-6-luna",
        transport=httpx.MockTransport(fake),
    )


def test_known_keys_reads_the_markers_of_every_page() -> None:
    first = [{"body": f"x\n<!-- watch-key: decreto-{n}-2026 -->"} for n in range(100)]
    second = [{"body": "<!-- watch-key: salario-pr -->"}, {"body": None}]
    with _actions(FakeGitHub([first, second])) as actions:
        keys = actions.known_keys()
    assert "decreto-99-2026" in keys
    assert "salario-pr" in keys
    assert len(keys) == 101


def test_an_issue_has_its_title_body_label_and_marker() -> None:
    fake = FakeGitHub(label=False)
    with _actions(fake) as actions:
        url = actions.open_issue(CANDIDATE)
    assert url == "https://github.com/owner/repo/issues/7"
    created_label = [r for r in fake.requests if r[1] == "/labels"]
    assert created_label[0][2]["name"] == "corpus-watch"
    [(_, _, body)] = [r for r in fake.requests if r[0] == "POST" and r[1] == "/issues"]
    assert body["title"] == "Normas: Decreto 0584 de 2025 — Viceministerio de Vivienda"
    assert body["labels"] == ["corpus-watch"]
    assert body["body"].endswith("<!-- watch-key: decreto-584-2025 -->\n")


def test_the_issue_body_neither_copies_the_excerpt_nor_mentions_anyone() -> None:
    body = issue_body(CANDIDATE, "openai:gpt-6-luna")
    assert "señora" not in body  # the source's text may name people
    assert "@alguien" not in body
    assert "`decreto-1077-2015`" in body
    assert "A new version of an article" in body
    assert "minvivienda, croma" in body


@pytest.mark.parametrize("change", [ChangeKind.AMENDMENT, ChangeKind.REPEAL])
def test_an_amendment_of_a_norm_outside_the_corpus_is_read_as_a_new_norm(
    change: ChangeKind,
) -> None:
    # Resolución 1048 de 2026 (issue #74): "amendment" of a resolution the corpus lacks.
    reading = classification(
        relevant=Relevance.UNSURE,
        affects=["new"],
        change=change,
        summary="Revoca parcialmente una resolución de 2022.",
        confidence=0.5,
        known_slugs=["decreto-1077-2015"],
    )
    body = issue_body(Candidate(ITEM, "resolucion-1048-2026", ("minvivienda",), reading), "m")
    assert f"`{change.value}`" in body
    assert "«Adding a document»" in body
    assert "si no, cerrar el issue con el motivo" in body
    assert "A new version of an article" not in body
    assert "valid_to" not in body


def test_an_amendment_of_a_corpus_document_keeps_its_steps() -> None:
    reading = classification(
        relevant=Relevance.YES,
        affects=["new", "decreto-1077-2015"],
        change=ChangeKind.REPEAL,
        summary="Deroga un artículo.",
        confidence=0.9,
        known_slugs=["decreto-1077-2015"],
    )
    body = issue_body(Candidate(ITEM, "decreto-584-2025", ("minvivienda",), reading), "m")
    assert "Confirmar la derogatoria" in body


def test_an_unclassified_candidate_says_so() -> None:
    candidate = Candidate(ITEM, "decreto-584-2025", ("minvivienda",), None, error="cut off")
    assert "**Sin clasificar** (cut off)" in issue_body(candidate, "m")


def test_issue_title_for_items_without_a_number() -> None:
    page = WatchItem(
        source="page:fna",
        external_id="abc",
        kind=ItemKind.PAGE,
        title="FNA, crédito hipotecario: la página cambió",
        url="https://www.fna.gov.co/personas/vivienda/credito-hipotecario",
        entity="FNA",
    )
    title = issue_title(Candidate(page, "page:fna:abc", ("page:fna",), READING))
    assert title == "Normas: FNA, crédito hipotecario: la página cambió — FNA"


def test_the_wage_pr_adds_the_row_on_its_own_branch() -> None:
    fake = FakeGitHub()
    with _actions(fake) as actions:
        url = actions.propose_wage(FINDING)
    assert url == "https://github.com/owner/repo/pulls/7"
    calls = [(method, path) for method, path, _ in fake.requests]
    assert ("POST", "/git/refs") in calls
    ref = next(body for _, path, body in fake.requests if path == "/git/refs")
    assert ref == {"ref": "refs/heads/watch-salario-2027", "sha": "abc123"}
    put = next(body for method, _, body in fake.requests if method == "PUT")
    assert put["branch"] == "watch-salario-2027"
    assert put["sha"] == "file-sha"
    manifest = base64.b64decode(put["content"]).decode("utf-8")
    assert "  - year: 2027\n    amount_cop: 2000000\n    decree: Decreto 1600 de 2026\n" in manifest
    pull = next(body for _, path, body in fake.requests if path == "/pulls")
    assert pull["base"] == "main"
    assert "nunca se fusiona solo" in pull["body"]
    assert "<!-- watch-key: decreto-1600-2026 -->" in pull["body"]
    assert ("POST", "/issues/7/labels") in calls
    assert not any(path.endswith("/merge") for _, path in calls)


def test_github_refusals_are_action_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "Resource not accessible"})

    actions = GitHubActions("t", "owner/repo", TODAY, "m", transport=httpx.MockTransport(handler))
    with pytest.raises(WatchActionError, match="403 Resource not accessible"):
        actions.known_keys()


def test_github_needs_a_token() -> None:
    with pytest.raises(WatchActionError, match="WATCH_BOT_TOKEN"):
        GitHubActions("", "owner/repo", TODAY, "m")


def test_the_row_lands_at_the_end_of_minimum_wages_and_keeps_the_comments() -> None:
    text = REPO_MANIFEST.read_text(encoding="utf-8")
    edited = add_wage_row(text, FINDING)
    assert edited.count("# Suspended by the Consejo de Estado") == 1
    assert edited.index("year: 2027") < edited.index("subsidy_brackets:")
    assert edited.index("year: 2026") < edited.index("year: 2027")


def test_a_year_already_there_or_an_unverified_finding_is_refused() -> None:
    text = REPO_MANIFEST.read_text(encoding="utf-8")
    with pytest.raises(WatchActionError, match="already has a row"):
        add_wage_row(text, WageFinding(2026, "1469", 2025, 1, 1, SIDN_2027, None))
    with pytest.raises(WatchActionError, match="do not agree"):
        add_wage_row(text, WageFinding(2027, "1600", 2026, 2_000_000, 1_900_000, SIDN_2027, "x"))


# --- The wage finder -------------------------------------------------------------------------

WAGE_TEXT = (
    "Artículo 1°. Salario Mínimo Legal Mensual vigente para el año 2027. Fijar a partir del "
    "primero (1º) de enero de 2027 como Salario Mínimo Legal Mensual, la suma de dos millones "
    "de pesos ($2.000.000)."
)


class WageFetcher:
    """Serves the SIDN PDF (as fake bytes) and Cancillería's page; 404 for anything else."""

    def __init__(self, cancilleria_amount: str = "$2.000.000") -> None:
        self.cancilleria = (
            "<html><body><p>Fijar a partir del primero (1o) de enero de 2027 como Salario "
            f"Mínimo Legal Mensual, la suma de DOS MILLONES DE PESOS ({cancilleria_amount}).</p>"
            "</body></html>"
        )
        self.asked: list[str] = []

    def fetch(self, url: str) -> FetchedPage:
        self.asked.append(url)
        status = 200 if url.endswith("decreto_1600_2026.htm") else 404
        return FetchedPage(
            url=url, status=status, html=self.cancilleria, fetched_at=datetime.now(UTC)
        )

    def fetch_file(self, url: str) -> FetchedFile:
        self.asked.append(url)
        if url == SIDN_2027:
            return FetchedFile(url, 200, b"%PDF-1.7 fake", "application/pdf", datetime.now(UTC))
        if "sidn" in url:
            raise FetchError(f"GET {url} failed")
        return FetchedFile(url, 404, b"", "text/html", datetime.now(UTC))


def _tavily(results: list[dict[str, Any]]) -> TavilyClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": results})

    return TavilyClient("tvly-test", transport=httpx.MockTransport(handler))


REQUEST = WatchRequest(modes=frozenset({WatchMode.DAILY}), today=TODAY, since=date(2026, 12, 29))
NEWS = {
    "title": "Gobierno fija el salario mínimo de 2027",
    "url": "https://www.example.com/noticia",
    "content": "Con el Decreto 1600 de 2026 el salario mínimo para 2027 queda en dos millones.",
}


def test_the_finder_reads_the_decree_from_the_news_twice() -> None:
    fetcher = WageFetcher()
    finder = SidnWageFinder(fetcher, _tavily([NEWS]), pdf_text=lambda content: WAGE_TEXT)
    [finding] = finder.find(2027, [], REQUEST)
    assert finding.decree == "Decreto 1600 de 2026"
    assert finding.amount == finding.check_amount == 2_000_000
    assert finding.official_url == SIDN_2027
    assert finding.verified
    assert finding.key == "decreto-1600-2026"


def test_the_finder_reports_readings_that_disagree() -> None:
    finder = SidnWageFinder(
        WageFetcher("$1.990.000"), _tavily([NEWS]), pdf_text=lambda content: WAGE_TEXT
    )
    [finding] = finder.find(2027, [], REQUEST)
    assert finding.amount == 2_000_000
    assert finding.check_amount == 1_990_000
    assert not finding.verified


def test_the_finder_takes_numbers_from_the_run_items_too() -> None:
    decree = WatchItem(
        source="croma",
        external_id="1",
        kind=ItemKind.DECREE,
        title="Decreto 1600 de 2026",
        url="https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=1",
        number="1600",
        issued_on=date(2026, 12, 29),
        excerpt="Por el cual se fija el salario mínimo mensual legal",
    )
    finder = SidnWageFinder(WageFetcher(), None, pdf_text=lambda content: WAGE_TEXT)
    [finding] = finder.find(2027, [decree], REQUEST)
    assert finding.verified


def test_without_the_sidn_pdf_the_finding_has_a_problem() -> None:
    news = {**NEWS, "content": "El Decreto 1700 de 2026 fija el salario mínimo de 2027."}
    finder = SidnWageFinder(WageFetcher(), _tavily([news]), pdf_text=lambda content: WAGE_TEXT)
    [finding] = finder.find(2027, [], REQUEST)
    assert finding.problem == "el SIDN no tiene el decreto"
    assert not finding.verified


def test_a_decree_found_by_tavily_counts_even_without_its_date() -> None:
    transitory = WatchItem(
        source="tavily",
        external_id="abc",
        kind=ItemKind.DECREE,
        title="Decreto 159 de 2026 Nivel Nacional",
        url="https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=192181&dt=S",
        number="159",
        issued_on=date(2026, 2, 20),
        excerpt="Por el cual se fija transitoriamente el salario mínimo mensual legal del año",
        year=2026,
    )
    fetcher = WageFetcher()
    finder = SidnWageFinder(fetcher, None, pdf_text=lambda content: WAGE_TEXT)
    [finding] = finder.find(2026, [transitory], REQUEST)
    assert finding.decree == "Decreto 0159 de 2026"
    assert finding.key == "decreto-159-2026"


def test_a_decree_that_only_mentions_the_wage_is_not_a_finding() -> None:
    transport = WatchItem(
        source="croma",
        external_id="2614",
        kind=ItemKind.DECREE,
        title="Decreto 1601 de 2026",
        url="https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=2",
        number="1601",
        issued_on=date(2026, 12, 29),
        excerpt="Fija el auxilio de transporte de quienes devengan hasta dos salario minimo",
    )

    class TransportFetcher(WageFetcher):
        def fetch(self, url: str) -> FetchedPage:
            html = "<p>Fijar el auxilio de transporte en la suma de ($200.000).</p>"
            return FetchedPage(url=url, status=200, html=html, fetched_at=datetime.now(UTC))

        def fetch_file(self, url: str) -> FetchedFile:
            return FetchedFile(url, 200, b"%PDF-1.7 fake", "application/pdf", datetime.now(UTC))

    finder = SidnWageFinder(
        TransportFetcher(), None, pdf_text=lambda content: "Fijar el auxilio de transporte."
    )
    assert finder.find(2027, [transport], REQUEST) == []
