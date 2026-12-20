"""Run the corpus watch (SPEC 15c): collect, filter, deduplicate, classify, act, remember.

Sources that fail do not stop the run: they are reported and counted, and the third failure in
a row raises one "source down" alert. Items are deduplicated by norm across sources, against
the keys seen in earlier runs and against the issues already opened. Only what the classifier
does not rule out (or could not read) reaches an action. A dry run acts on nothing and keeps no
state; a backtest is a dry run with an end date.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sobreplano.domain.errors import ClassificationError, WatchSourceError
from sobreplano.domain.ports import Classifier, WatchActions, WatchSource
from sobreplano.domain.watch import (
    Candidate,
    CorpusEntry,
    WatchItem,
    WatchMode,
    WatchRequest,
    is_noise,
    watch_key,
)
from sobreplano.domain.watch_state import RunState, record_failure, record_success

MAX_CLASSIFIED_PER_RUN = 120  # beyond this, items wait for the next run (cost bound)
# Sources that always bring items: three empty runs in a row mean their markup changed.
EXPECT_ITEMS = frozenset({"minvivienda"})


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
    already_seen: int = 0
    classified: int = 0
    deferred: int = 0
    candidates: list[Candidate] = field(default_factory=list[Candidate])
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


class RegulationWatch:
    """Runs the sources, the filter, the classifier and the actions over a RunState."""

    def __init__(
        self,
        sources: Sequence[WatchSource],
        classifier: Classifier,
        corpus: Sequence[CorpusEntry],
        actions: WatchActions,
    ) -> None:
        self._sources = list(sources)
        self._classifier = classifier
        self._corpus = list(corpus)
        self._actions = actions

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
        for key, (item, sources) in found.items():
            if is_noise(item):
                report.noise += 1
                continue
            if key in known:
                report.already_seen += 1
                continue
            if report.classified >= MAX_CLASSIFIED_PER_RUN:
                report.deferred += 1  # not marked seen: the next run gets it
                continue
            candidate = self._classify(item, key, tuple(sources), report)
            if not run.dry_run:
                state.seen.setdefault(key, run.today)
            if candidate is not None:
                report.candidates.append(candidate)
        if not run.dry_run:
            for candidate in report.candidates:
                report.actions.append(self._actions.open_issue(candidate))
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
                entry.alert = self._actions.source_down(source.name, str(error))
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
                entry.alert = self._actions.source_down(
                    source.name, "tres corridas seguidas sin elementos: ¿cambió su HTML?"
                )
        return result.items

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
