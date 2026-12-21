"""Unit tests for running the corpus watch: dedup, noise, failures, dry runs and actions."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from sobreplano.application.watch_regulations import (
    MAX_CLASSIFIED_PER_RUN,
    RegulationWatch,
    WatchRun,
)
from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import ClassificationError, WatchActionError, WatchSourceError
from sobreplano.domain.regulations import MinimumWage
from sobreplano.domain.watch import (
    Candidate,
    ChangeKind,
    Classification,
    CorpusEntry,
    DocumentText,
    ItemKind,
    Relevance,
    SourceResult,
    WageFinding,
    WatchItem,
    WatchMode,
    WatchRequest,
)
from sobreplano.domain.watch_state import RunState

TODAY = date(2026, 12, 21)
WEEKLY = frozenset({WatchMode.WEEKLY})


def _decree(number: str, source: str = "minvivienda", title: str | None = None) -> WatchItem:
    return WatchItem(
        source=source,
        external_id=f"{source}-{number}",
        kind=ItemKind.DECREE,
        title=title or f"Decreto {number} de 2026",
        url="https://www.minvivienda.gov.co/normativa",
        number=number,
        issued_on=date(2026, 12, 18),
    )


NOISE = WatchItem(
    source="minvivienda",
    external_id="r1",
    kind=ItemKind.RESOLUTION,
    title="Resolución 1057 - 2026",
    url="https://www.minvivienda.gov.co/normativa",
    number="1057",
    issued_on=date(2026, 12, 18),
    excerpt="Por la cual se asignan ciento siete (107) subsidios familiares de vivienda",
)


class FakeSource:
    def __init__(
        self,
        name: str,
        items: Sequence[WatchItem] = (),
        error: str | None = None,
        modes: frozenset[WatchMode] = WEEKLY,
    ) -> None:
        self.name = name
        self.items = list(items)
        self.error = error
        self.modes = modes
        self.requests: list[WatchRequest] = []

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        return bool(modes & self.modes)

    def collect(self, request: WatchRequest) -> SourceResult:
        self.requests.append(request)
        if self.error:
            raise WatchSourceError(self.error)
        return SourceResult(items=self.items, known={"k": "v"}, credits=1)


class FakeClassifier:
    model = "fake:model"

    def __init__(self, no: set[str] | None = None, failing: set[str] | None = None) -> None:
        self.no = no or set()
        self.failing = failing or set()
        self.seen: list[str] = []
        self.excerpts: list[str] = []

    def classify(self, item: WatchItem, corpus: Sequence[CorpusEntry]) -> Classification:
        self.seen.append(item.title)
        self.excerpts.append(item.excerpt)
        if item.title in self.failing:
            raise ClassificationError("cut off")
        relevant = Relevance.NO if item.title in self.no else Relevance.YES
        call = LlmCall("fake:model", 10, 5, Decimal("0.001"), "v1")
        return Classification(relevant, ("new",), ChangeKind.NEW_NORM, "resumen", 0.8, call)


class FakeActions:
    def __init__(self, known: set[str] | None = None) -> None:
        self.known = known or set()
        self.issues: list[Candidate] = []
        self.down: list[tuple[str, str]] = []

    def known_keys(self) -> set[str]:
        return set(self.known)

    def open_issue(self, candidate: Candidate) -> str:
        self.issues.append(candidate)
        return f"https://github.com/x/y/issues/{len(self.issues)}"

    def source_down(self, source: str, reason: str) -> str:
        self.down.append((source, reason))
        return "https://github.com/x/y/issues/99"

    def propose_wage(self, finding: WageFinding) -> str:
        return "https://github.com/x/y/pull/1"


class FakeReader:
    """Serves a DocumentText by URL; an unknown URL fails as a fetch would."""

    def __init__(self, documents: dict[str, DocumentText | None]) -> None:
        self.documents = documents
        self.read_urls: list[str] = []

    def read(self, item: WatchItem) -> DocumentText | None:
        self.read_urls.append(item.url)
        if item.url not in self.documents:
            raise WatchSourceError(f"GET {item.url} failed: ConnectTimeout")
        return self.documents[item.url]


def _watch(
    sources: Sequence[FakeSource],
    classifier: FakeClassifier | None = None,
    actions: FakeActions | None = None,
    reader: FakeReader | None = None,
) -> tuple[RegulationWatch, FakeClassifier, FakeActions]:
    classifier = classifier or FakeClassifier()
    actions = actions or FakeActions()
    watch = RegulationWatch(sources, classifier, [], actions, reader=reader)
    return watch, classifier, actions


def _act(number: str, kind: ItemKind = ItemKind.CIRCULAR) -> WatchItem:
    return WatchItem(
        source="minvivienda",
        external_id=f"{kind.value}-{number}",
        kind=kind,
        title=f"{kind.value} {number} de 2026",
        url=f"https://www.minvivienda.gov.co/sites/default/files/normativa/{number}-2026.pdf",
        number=number,
        issued_on=date(2026, 12, 18),
        excerpt="Modificación No. 2 de la Circular No. 0007 del 1 de diciembre de 2026",
    )


def test_one_issue_per_norm_even_if_two_sources_find_it() -> None:
    sources = [
        FakeSource("minvivienda", [_decree("0159")]),
        FakeSource("croma", [_decree("159", source="croma")]),
    ]
    watch, classifier, actions = _watch(sources)
    state = RunState()
    report = watch.run(WatchRun(WEEKLY, TODAY), state)
    assert len(actions.issues) == 1
    assert actions.issues[0].sources == ("minvivienda", "croma")
    assert classifier.seen == ["Decreto 0159 de 2026"]
    assert report.collected == 2
    assert state.seen == {"decreto-159-2026": TODAY}
    assert report.cost_usd == Decimal("0.001")


def test_noise_is_dropped_before_the_model() -> None:
    watch, classifier, actions = _watch([FakeSource("minvivienda", [NOISE])])
    report = watch.run(WatchRun(WEEKLY, TODAY), RunState())
    assert report.noise == 1
    assert classifier.seen == []
    assert actions.issues == []


def test_a_second_run_does_not_repeat_issues() -> None:
    watch, _, actions = _watch([FakeSource("minvivienda", [_decree("0001")])])
    state = RunState()
    watch.run(WatchRun(WEEKLY, TODAY), state)
    report = watch.run(WatchRun(WEEKLY, date(2026, 12, 28)), state)
    assert len(actions.issues) == 1
    assert report.already_seen == 1


def test_keys_of_existing_issues_are_not_repeated() -> None:
    actions = FakeActions(known={"decreto-1-2026"})
    watch, classifier, _ = _watch([FakeSource("minvivienda", [_decree("0001")])], actions=actions)
    watch.run(WatchRun(WEEKLY, TODAY), RunState())
    assert classifier.seen == []
    assert actions.issues == []


def test_irrelevant_items_are_remembered_but_open_nothing() -> None:
    item = _decree("0002", title="Decreto de agua")
    watch, _, actions = _watch(
        [FakeSource("minvivienda", [item])], FakeClassifier(no={"Decreto de agua"})
    )
    state = RunState()
    report = watch.run(WatchRun(WEEKLY, TODAY), state)
    assert actions.issues == []
    assert report.candidates == []
    assert "decreto-2-2026" in state.seen


def test_a_failed_classification_still_opens_an_issue() -> None:
    item = _decree("0003", title="Decreto difícil")
    watch, _, actions = _watch(
        [FakeSource("minvivienda", [item])], FakeClassifier(failing={"Decreto difícil"})
    )
    watch.run(WatchRun(WEEKLY, TODAY), RunState())
    [issue] = actions.issues
    assert issue.classification is None
    assert issue.error == "cut off"


def test_a_failing_source_does_not_stop_the_run_and_alerts_on_the_third_failure() -> None:
    broken = FakeSource("page:fna", error="HTTP 503")
    watch, _, actions = _watch([broken, FakeSource("minvivienda", [_decree("0004")])])
    state = RunState()
    for week in range(4):
        report = watch.run(WatchRun(WEEKLY, date(2026, 12, 7 + 7 * week)), state)
        assert report.failed_sources == ["page:fna"]
    assert actions.down == [("page:fna", "HTTP 503")]  # once, on the third failure
    assert state.sources["page:fna"].failures == 4
    assert len(actions.issues) == 1


def test_a_list_that_goes_quiet_raises_an_alert() -> None:
    source = FakeSource("minvivienda", [_decree("0005")])
    watch, _, actions = _watch([source])
    state = RunState()
    watch.run(WatchRun(WEEKLY, date(2026, 11, 30)), state)
    source.items = []
    for week in range(3):
        watch.run(WatchRun(WEEKLY, date(2026, 12, 7 + 7 * week)), state)
    assert actions.down == [
        ("minvivienda", "tres corridas seguidas sin elementos: ¿cambió su HTML?")
    ]


def test_since_is_the_day_after_the_last_good_run() -> None:
    source = FakeSource("minvivienda")
    watch, _, _ = _watch([source])
    state = RunState()
    watch.run(WatchRun(WEEKLY, date(2026, 12, 14)), state)
    watch.run(WatchRun(WEEKLY, TODAY), state)
    assert source.requests[0].since == date(2026, 12, 7)  # a week back the first time
    assert source.requests[1].since == date(2026, 12, 15)
    assert source.requests[1].known == {"k": "v"}


def test_a_second_run_on_the_same_day_does_not_ask_for_tomorrow() -> None:
    source = FakeSource("tavily")
    watch, _, _ = _watch([source])
    state = RunState()
    watch.run(WatchRun(WEEKLY, TODAY), state)
    watch.run(WatchRun(WEEKLY, TODAY), state)
    assert source.requests[1].since == TODAY


def test_a_dry_run_acts_on_nothing_and_keeps_no_state() -> None:
    watch, _, actions = _watch(
        [FakeSource("minvivienda", [_decree("0006")]), FakeSource("x", error="boom")]
    )
    state = RunState()
    report = watch.run(WatchRun(WEEKLY, TODAY, dry_run=True), state)
    assert len(report.candidates) == 1
    assert actions.issues == []
    assert actions.down == []
    assert state.seen == {}
    assert state.sources["minvivienda"].last_success is None


def test_a_backtest_passes_its_dates_to_the_sources() -> None:
    source = FakeSource("minvivienda")
    watch, _, _ = _watch([source])
    run = WatchRun(WEEKLY, TODAY, dry_run=True, since=date(2025, 12, 1), until=date(2026, 8, 31))
    watch.run(run, RunState())
    assert source.requests[0].since == date(2025, 12, 1)
    assert source.requests[0].until == date(2026, 8, 31)


def test_sources_outside_the_modes_do_not_run() -> None:
    weekly_only = FakeSource("minvivienda", [_decree("0007")])
    watch, _, _ = _watch([weekly_only])
    watch.run(WatchRun(frozenset({WatchMode.DAILY}), TODAY), RunState())
    assert weekly_only.requests == []


def test_classifications_are_capped_per_run() -> None:
    items = [_decree(str(n)) for n in range(1, MAX_CLASSIFIED_PER_RUN + 6)]
    watch, _, _ = _watch([FakeSource("minvivienda", items)])
    state = RunState()
    report = watch.run(WatchRun(WEEKLY, TODAY), state)
    assert report.classified == MAX_CLASSIFIED_PER_RUN
    assert report.deferred == 5
    assert len(state.seen) == MAX_CLASSIFIED_PER_RUN  # the rest wait for the next run


def test_the_report_is_plain_json() -> None:
    watch, _, _ = _watch([FakeSource("minvivienda", [_decree("0008")])])
    data = watch.run(WatchRun(WEEKLY, TODAY), RunState()).to_json()
    assert data["counts"]["candidates"] == 1
    assert data["candidates"][0]["key"] == "decreto-8-2026"
    assert data["sources"][0]["credits"] == 1


# --- The minimum wage ------------------------------------------------------------------------


SIDN = "https://sidn.ramajudicial.gov.co/x.pdf"
WAGE_2026 = MinimumWage(2026, 1_750_905, "Decreto 1469 de 2025", "https://x.gov.co/1469")
DAILY = frozenset({WatchMode.DAILY})


class FakeFinder:
    def __init__(self, findings: list[WageFinding]) -> None:
        self.findings = findings
        self.years: list[int] = []

    def find(
        self, year: int, items: Sequence[WatchItem], request: WatchRequest
    ) -> list[WageFinding]:
        self.years.append(year)
        return self.findings


class PrActions(FakeActions):
    def __init__(self, fail: bool = False) -> None:
        super().__init__()
        self.fail = fail
        self.prs: list[WageFinding] = []

    def propose_wage(self, finding: WageFinding) -> str:
        if self.fail:
            raise WatchActionError("HTTP 422")
        self.prs.append(finding)
        return "https://github.com/x/y/pull/1"


def _wage_watch(
    findings: list[WageFinding], actions: PrActions, items: Sequence[WatchItem] = ()
) -> RegulationWatch:
    return RegulationWatch(
        [FakeSource("croma", items, modes=DAILY)],
        FakeClassifier(),
        [],
        actions,
        wage_finder=FakeFinder(findings),
        wages=[WAGE_2026],
    )


def test_a_verified_new_wage_becomes_a_pr_once() -> None:
    finding = WageFinding(2027, "1600", 2026, 2_000_000, 2_000_000, SIDN, "https://c")
    actions = PrActions()
    state = RunState()
    report = _wage_watch([finding], actions).run(WatchRun(DAILY, date(2026, 12, 30)), state)
    assert actions.prs == [finding]
    assert state.wage_year_proposed == 2027
    assert report.wages == [(finding, "PR")]
    assert actions.issues == []
    second = _wage_watch([finding], actions).run(WatchRun(DAILY, date(2026, 12, 31)), state)
    assert second.wages == [(finding, "ya visto")]
    assert len(actions.prs) == 1


def test_readings_that_disagree_open_an_issue_not_a_pr() -> None:
    finding = WageFinding(2027, "1600", 2026, 2_000_000, 1_990_000, SIDN, "https://c")
    actions = PrActions()
    _wage_watch([finding], actions).run(WatchRun(DAILY, date(2026, 12, 30)), RunState())
    assert actions.prs == []
    [issue] = actions.issues
    assert issue.key == "decreto-1600-2026"
    assert issue.classification is not None
    assert issue.classification.change is ChangeKind.MINIMUM_WAGE
    assert "no coinciden" in issue.classification.summary


def test_the_decree_in_the_manifest_needs_nothing() -> None:
    finding = WageFinding(2026, "1469", 2025, 1_750_905, 1_750_905, SIDN, "https://c")
    actions = PrActions()
    report = _wage_watch([finding], actions).run(WatchRun(DAILY, date(2026, 1, 5)), RunState())
    assert report.wages == [(finding, "ya está en el manifiesto")]
    assert actions.issues == []
    assert actions.prs == []


def test_a_new_decree_with_the_same_amount_is_an_issue() -> None:
    transitory = WageFinding(2026, "0159", 2026, 1_750_905, 1_750_905, SIDN, "https://c")
    actions = PrActions()
    _wage_watch([transitory], actions).run(WatchRun(DAILY, date(2026, 1, 20)), RunState())
    [issue] = actions.issues
    assert issue.classification is not None
    assert "mismo monto" in issue.classification.summary


def test_a_failed_pr_falls_back_to_an_issue() -> None:
    finding = WageFinding(2027, "1600", 2026, 2_000_000, 2_000_000, SIDN, "https://c")
    actions = PrActions(fail=True)
    state = RunState()
    report = _wage_watch([finding], actions).run(WatchRun(DAILY, date(2026, 12, 30)), state)
    assert report.wages == [(finding, "issue (falló el PR)")]
    assert len(actions.issues) == 1
    assert state.wage_year_proposed is None


def test_a_croma_item_for_the_wage_decree_is_not_classified_again() -> None:
    finding = WageFinding(2027, "1600", 2026, 2_000_000, 2_000_000, SIDN, "https://c")
    decree = replace(
        _decree("1600", source="croma", title="Decreto 1600 de 2026"),
        issued_on=date(2026, 12, 29),
    )
    actions = PrActions()
    watch = _wage_watch([finding], actions, items=[decree])
    report = watch.run(WatchRun(DAILY, date(2026, 12, 30)), RunState())
    assert report.classified == 0
    assert report.already_seen == 1


def test_a_backtest_looks_for_the_wage_of_its_last_year() -> None:
    finder = FakeFinder([])
    watch = RegulationWatch([], FakeClassifier(), [], PrActions(), wage_finder=finder)
    run = WatchRun(WEEKLY, TODAY, dry_run=True, since=date(2025, 12, 1), until=date(2026, 8, 31))
    watch.run(run, RunState())
    assert finder.years == [2026]


def test_a_circular_is_classified_with_the_text_of_its_pdf() -> None:
    item = _act("0015")
    reader = FakeReader({item.url: DocumentText("PARA: hogares damnificados por el sismo")})
    watch, classifier, _ = _watch([FakeSource("minvivienda", [item])], reader=reader)
    report = watch.run(WatchRun(WEEKLY, TODAY), RunState())
    assert classifier.excerpts == ["PARA: hogares damnificados por el sismo"]
    assert report.pdfs_read == 1
    assert report.candidates[0].item.excerpt == "PARA: hogares damnificados por el sismo"


def test_a_pdf_that_names_a_household_is_noise_and_never_reaches_the_model() -> None:
    item = _act("1048", ItemKind.RESOLUTION)
    document = DocumentText(
        "Por medio de la cual se revoca parcialmente la Resolución nro. 1723",
        "RESUELVE: Artículo 1. … asignado al hogar con ID [ID], correspondiente a la señora "
        "[NOMBRE], identificada con cédula de ciudadanía nro. [NÚMERO]",
    )
    watch, classifier, actions = _watch(
        [FakeSource("minvivienda", [item])], reader=FakeReader({item.url: document})
    )
    state = RunState()
    report = watch.run(WatchRun(WEEKLY, TODAY), state)
    assert classifier.seen == []
    assert actions.issues == []
    assert (report.noise, report.noise_in_pdf, report.classified) == (1, 1, 0)
    assert state.seen == {"resolucion-1048-2026": TODAY}  # its PDF is not fetched again
    assert report.to_json()["counts"]["noise_in_pdf"] == 1


def test_a_pdf_that_cannot_be_read_keeps_the_summary_and_is_reported() -> None:
    item = _act("0016")
    watch, classifier, actions = _watch([FakeSource("minvivienda", [item])], reader=FakeReader({}))
    report = watch.run(WatchRun(WEEKLY, TODAY), RunState())
    assert classifier.excerpts == [item.excerpt]
    assert len(actions.issues) == 1
    assert report.pdfs_read == 0
    assert report.pdf_failures == [f"circular-16-2026: GET {item.url} failed: ConnectTimeout"]
    assert report.to_json()["pdf_failures"] == report.pdf_failures


def test_only_resolutions_and_circulars_about_to_be_classified_are_read() -> None:
    circulars = [_act(f"00{n}") for n in (21, 22)]
    reader = FakeReader({c.url: DocumentText("texto") for c in circulars})
    sources = [FakeSource("minvivienda", [_decree("0159"), NOISE, *circulars])]
    watch, _, _ = _watch(sources, reader=reader)
    report = watch.run(WatchRun(WEEKLY, TODAY, max_classified=2), RunState())
    # The decree is classified from its summary, the list's noise is never fetched and the
    # circular beyond the cap waits for the next run.
    assert reader.read_urls == [circulars[0].url]
    assert report.deferred == 1


def test_a_dry_run_reads_pdfs_but_remembers_nothing() -> None:
    item = _act("1048", ItemKind.RESOLUTION)
    document = DocumentText("x", "RESUELVE: al hogar con ID [ID]")
    watch, _, _ = _watch(
        [FakeSource("minvivienda", [item])], reader=FakeReader({item.url: document})
    )
    state = RunState()
    report = watch.run(WatchRun(WEEKLY, TODAY, dry_run=True), state)
    assert report.noise_in_pdf == 1
    assert state.seen == {}
