"""Run the corpus watch (SPEC 15c): collect, filter, deduplicate, read, classify, act, remember.

Sources that fail do not stop the run: they are reported and counted, and the third failure in
a row raises one "source down" alert. Items are deduplicated by norm across sources, against
the keys seen in earlier runs and against the issues already opened. A resolution or circular
about to be classified is read from its PDF first and filtered again; a PDF that cannot be read
leaves the item as it was. Only what the classifier does not rule out (or could not read)
reaches an action. A dry run acts on nothing and keeps no
state; a backtest is a dry run with an end date.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

from sobreplano.domain.errors import ClassificationError, WatchActionError, WatchSourceError
from sobreplano.domain.ports import (
    Classifier,
    DocumentReader,
    WageFinder,
    WatchActions,
    WatchSource,
)
from sobreplano.domain.regulations import MinimumWage
from sobreplano.domain.watch import (
    READ_KINDS,
    Candidate,
    ChangeKind,
    CorpusEntry,
    ItemKind,
    Relevance,
    WageFinding,
    WatchItem,
    WatchMode,
    WatchRequest,
    classification,
    is_noise,
    parse_norm_heading,
    wage_year,
    watch_key,
)
from sobreplano.domain.watch_state import RunState, record_failure, record_success

MAX_CLASSIFIED_PER_RUN = 120  # beyond this, items wait for the next run (cost bound)
# Sources that always bring items: three empty runs in a row mean their markup changed.
EXPECT_ITEMS = frozenset({"minvivienda"})
WAGE_SOURCE = "salario"


@dataclass
class SourceReport:
    """What one source did in a run."""

    name: str
    ok: bool
    items: int = 0
    credits: int = 0
    notes: list[str] = field(default_factory=list[str])
    error: str | None = None
    alert: str | None = None  # URL or text of the alert raised this run


@dataclass
class WatchReport:
    """The JSON report of a run (written to the job summary)."""

    modes: list[str]
    today: date
    dry_run: bool
    sources: list[SourceReport] = field(default_factory=list[SourceReport])
    collected: int = 0
    noise: int = 0
    noise_in_pdf: int = 0  # of noise: told apart only by the text of the PDF
    pdfs_read: int = 0
    pdf_failures: list[str] = field(default_factory=list[str])  # "key: error"
    already_seen: int = 0
    classified: int = 0
    deferred: int = 0
    candidates: list[Candidate] = field(default_factory=list[Candidate])
    wages: list[tuple[WageFinding, str]] = field(default_factory=list[tuple[WageFinding, str]])
    actions: list[str] = field(default_factory=list[str])
    cost_usd: Decimal = Decimal(0)

    @property
    def failed_sources(self) -> list[str]:
        """Names of the sources that failed."""
        return [source.name for source in self.sources if not source.ok]

    def to_json(self) -> dict[str, Any]:
        """Plain values: counts, sources, candidates and cost."""
        return {
            "modes": self.modes,
            "today": self.today.isoformat(),
            "dry_run": self.dry_run,
            "counts": {
                "collected": self.collected,
                "noise": self.noise,
                "noise_in_pdf": self.noise_in_pdf,
                "pdfs_read": self.pdfs_read,
                "already_seen": self.already_seen,
                "classified": self.classified,
                "deferred": self.deferred,
                "candidates": len(self.candidates),
            },
            "sources": [
                {
                    "name": s.name,
                    "ok": s.ok,
                    "items": s.items,
                    "credits": s.credits,
                    "notes": s.notes,
                    "error": s.error,
                    "alert": s.alert,
                }
                for s in self.sources
            ],
            "pdf_failures": self.pdf_failures,
            "candidates": [
                {
                    "key": c.key,
                    "title": c.item.title,
                    "url": c.item.url,
                    "sources": list(c.sources),
                    "relevant": c.classification.relevant.value if c.classification else None,
                    "affects": list(c.classification.affects) if c.classification else [],
                    "change": c.classification.change.value if c.classification else None,
                    "summary": c.classification.summary if c.classification else None,
                    "error": c.error,
                }
                for c in self.candidates
            ],
            "wages": [
                {
                    "year": finding.year,
                    "decree": finding.decree,
                    "amount": finding.amount,
                    "check_amount": finding.check_amount,
                    "official_url": finding.official_url,
                    "check_url": finding.check_url,
                    "problem": finding.problem,
                    "decision": decision,
                }
                for finding, decision in self.wages
            ],
            "actions": self.actions,
            "cost_usd": str(self.cost_usd),
        }


@dataclass(frozen=True)
class WatchRun:
    """The parameters of one run."""

    modes: frozenset[WatchMode]
    today: date
    dry_run: bool = False
    since: date | None = None  # overrides every source's since (backtests)
    until: date | None = None
    max_classified: int = MAX_CLASSIFIED_PER_RUN


class RegulationWatch:
    """Runs the sources, the filter, the classifier and the actions over a RunState."""

    def __init__(
        self,
        sources: Sequence[WatchSource],
        classifier: Classifier,
        corpus: Sequence[CorpusEntry],
        actions: WatchActions,
        wage_finder: WageFinder | None = None,
        wages: Sequence[MinimumWage] = (),
        reader: DocumentReader | None = None,
    ) -> None:
        self._sources = list(sources)
        self._classifier = classifier
        self._corpus = list(corpus)
        self._actions = actions
        self._wage_finder = wage_finder
        self._wages = {wage.year: wage for wage in wages}
        self._reader = reader

    def run(self, run: WatchRun, state: RunState) -> WatchReport:
        """One run. Mutates state unless run.dry_run (the caller saves it).

        Never raises for a source or a classification: they end up in the report.
        """
        report = WatchReport(
            modes=sorted(mode.value for mode in run.modes), today=run.today, dry_run=run.dry_run
        )
        found: dict[str, tuple[WatchItem, list[str]]] = {}
        for source in self._sources:
            if not source.runs_in(run.modes):
                continue
            items = self._collect(source, run, state, report)
            report.collected += len(items)
            for item in items:
                key = watch_key(item)
                if key in found:
                    found[key][1].append(source.name)
                else:
                    found[key] = (item, [source.name])
        known = set(state.seen) | self._actions.known_keys()
        # The wage decree goes through its own check; any source's item for it is skipped.
        known |= self._wage(run, state, report, [item for item, _ in found.values()], known)
        for key, (item, sources) in found.items():
            if is_noise(item):
                report.noise += 1
                continue
            if key in known:
                report.already_seen += 1
                continue
            if report.classified >= run.max_classified:
                report.deferred += 1  # not marked seen: the next run gets it
                continue
            item, noise = self._read(item, key, report)
            if noise:
                report.noise += 1
                report.noise_in_pdf += 1
                if not run.dry_run:
                    state.seen.setdefault(key, run.today)  # so its PDF is not fetched again
                continue
            candidate = self._classify(item, key, tuple(sources), report)
            if not run.dry_run:
                state.seen.setdefault(key, run.today)
            if candidate is not None:
                report.candidates.append(candidate)
        if not run.dry_run:
            for candidate in report.candidates:
                try:
                    report.actions.append(self._actions.open_issue(candidate))
                except WatchActionError as error:
                    # Not marked seen, so the next run tries again.
                    state.seen.pop(candidate.key, None)
                    report.actions.append(f"falló el issue de {candidate.key}: {error}")
            state.last_run = run.today
            state.prune(run.today)
        return report

    def _collect(
        self, source: WatchSource, run: WatchRun, state: RunState, report: WatchReport
    ) -> list[WatchItem]:
        source_state = state.source(source.name)
        request = WatchRequest(
            modes=run.modes,
            today=run.today,
            since=run.since or state.since(source.name, run.today),
            known=dict(source_state.known),
            until=run.until,
        )
        try:
            result = source.collect(request)
        except WatchSourceError as error:
            entry = SourceReport(source.name, ok=False, error=str(error))
            report.sources.append(entry)
            if not run.dry_run and record_failure(source_state, str(error)):
                entry.alert = self._alert(source.name, str(error))
            return []
        entry = SourceReport(
            source.name,
            ok=True,
            items=len(result.items),
            credits=result.credits,
            notes=result.notes,
        )
        report.sources.append(entry)
        if not run.dry_run:
            empty_alert = record_success(source_state, run.today, len(result.items), result.known)
            if empty_alert and source.name in EXPECT_ITEMS:
                entry.alert = self._alert(
                    source.name, "tres corridas seguidas sin elementos: ¿cambió su HTML?"
                )
        return result.items

    def _alert(self, source: str, reason: str) -> str:
        try:
            return self._actions.source_down(source, reason)
        except WatchActionError as error:
            return f"falló el aviso: {error}"

    def _wage(
        self,
        run: WatchRun,
        state: RunState,
        report: WatchReport,
        items: list[WatchItem],
        known: set[str],
    ) -> set[str]:
        """Find the year's wage decree; a verified new one becomes a PR, anything doubtful an
        issue. Returns the keys of the decrees it handled."""
        if self._wage_finder is None:
            return set()
        year = wage_year(run.until or run.today)
        source_state = state.source(WAGE_SOURCE)
        request = WatchRequest(
            modes=run.modes,
            today=run.today,
            since=run.since or state.since(WAGE_SOURCE, run.today),
            until=run.until,
        )
        try:
            findings = self._wage_finder.find(year, items, request)
        except WatchSourceError as error:
            entry = SourceReport(WAGE_SOURCE, ok=False, error=str(error))
            report.sources.append(entry)
            if not run.dry_run and record_failure(source_state, str(error)):
                entry.alert = self._alert(WAGE_SOURCE, str(error))
            return set()
        report.sources.append(SourceReport(WAGE_SOURCE, ok=True, items=len(findings)))
        if not run.dry_run:
            record_success(source_state, run.today, len(findings), {})
        handled: set[str] = set()
        for finding in findings:
            handled.add(finding.key)
            if finding.key in known:
                report.wages.append((finding, "ya visto"))
                continue
            decision = self._wage_decision(finding, state, run, report)
            report.wages.append((finding, decision))
            if not run.dry_run:
                state.seen.setdefault(finding.key, run.today)
        return handled

    def _wage_decision(
        self, finding: WageFinding, state: RunState, run: WatchRun, report: WatchReport
    ) -> str:
        row = self._wages.get(finding.year)
        if row is not None and _same_decree(row, finding) and row.amount_cop == finding.amount:
            return "ya está en el manifiesto"
        if row is None and finding.verified and state.wage_year_proposed != finding.year:
            if run.dry_run:
                return "PR"
            try:
                report.actions.append(self._actions.propose_wage(finding))
            except WatchActionError as error:
                report.actions.append(f"falló el PR del salario: {error}")
                report.candidates.append(_wage_candidate(finding, row, failed=str(error)))
                return "issue (falló el PR)"
            state.wage_year_proposed = finding.year
            return "PR"
        report.candidates.append(_wage_candidate(finding, row))
        return "issue"

    def _read(self, item: WatchItem, key: str, report: WatchReport) -> tuple[WatchItem, bool]:
        """The item with its PDF's text as the excerpt, and whether that text makes it noise.

        Only resolutions and circulars are read: their list summary is an epígrafe that often
        hides whom the act is for. A PDF that cannot be read keeps the item as it was and is
        reported, so a failed read never loses a norm.
        """
        if self._reader is None or item.kind not in READ_KINDS:
            return item, False
        try:
            document = self._reader.read(item)
        except WatchSourceError as error:
            report.pdf_failures.append(f"{key}: {error}")
            return item, False
        if document is None:
            return item, False
        report.pdfs_read += 1
        read = replace(item, excerpt=document.excerpt())
        return read, is_noise(read, document.text)

    def _classify(
        self, item: WatchItem, key: str, sources: tuple[str, ...], report: WatchReport
    ) -> Candidate | None:
        report.classified += 1
        try:
            reading = self._classifier.classify(item, self._corpus)
        except ClassificationError as error:
            # Losing a norm is worse than an issue to read: a failed reading still goes on.
            return Candidate(item, key, sources, None, error=str(error))
        if reading.call is not None and reading.call.cost_usd is not None:
            report.cost_usd += reading.call.cost_usd
        return Candidate(item, key, sources, reading) if reading.is_candidate else None


def _same_decree(row: MinimumWage, finding: WageFinding) -> bool:
    parsed = parse_norm_heading(row.decree)
    if parsed is None:
        return False
    _, number, year = parsed
    return number.lstrip("0") == finding.number.lstrip("0") and year == finding.decree_year


def _wage_candidate(
    finding: WageFinding, row: MinimumWage | None, failed: str | None = None
) -> Candidate:
    """An issue for a wage decree that cannot become a PR, with a summary written here."""
    if failed is not None:
        summary = (
            f"{finding.decree} fija el salario mínimo de {finding.year} en {finding.amount} "
            f"pesos (SIDN y Cancillería coinciden), pero no se pudo abrir el PR: {failed}. "
            "Agregar la fila a mano."
        )
    elif not finding.verified:
        summary = (
            f"{finding.decree} parece fijar el salario mínimo de {finding.year}, pero las dos "
            f"lecturas no coinciden (SIDN: {finding.amount}, Cancillería: "
            f"{finding.check_amount}). {finding.problem or ''} Leer el decreto y agregar la "
            "fila a mano."
        )
    elif row is None:
        summary = (
            f"{finding.decree} fija el salario mínimo de {finding.year} en {finding.amount} "
            "pesos, pero ya hay un PR del salario de ese año: revisar cuál decreto rige."
        )
    elif row.amount_cop == finding.amount:
        summary = (
            f"{finding.decree} fija para {finding.year} el mismo monto que el manifiesto "
            f"({row.decree}): revisar si la fila debe citar el decreto nuevo."
        )
    else:
        summary = (
            f"{finding.decree} fija {finding.amount} pesos para {finding.year}, y el manifiesto "
            f"tiene {row.amount_cop} ({row.decree}): revisar y corregir minimum_wages."
        )
    item = WatchItem(
        source=WAGE_SOURCE,
        external_id=finding.key,
        kind=ItemKind.DECREE,
        title=f"{finding.decree}, salario mínimo de {finding.year}",
        url=finding.official_url or finding.check_url or "https://www.funcionpublica.gov.co/",
        number=finding.number,
        entity="Ministerio del Trabajo",
    )
    reading = classification(
        relevant=Relevance.YES,
        affects=[],
        change=ChangeKind.MINIMUM_WAGE,
        summary=" ".join(summary.split()),
        confidence=1.0,
        known_slugs=[],
    )
    return Candidate(item, finding.key, (WAGE_SOURCE,), reading)
