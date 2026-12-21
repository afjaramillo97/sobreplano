"""State of the corpus watch between runs (SPEC 15c): per source, seen keys and the wage.

It lives as state.json on the regulation-watch branch, never in the database. Each source keeps
the day of its last good run, its consecutive failures and empty runs, and what it needs to
compare next time (page text, fingerprints, amendment ids).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

SEEN_RETENTION = timedelta(days=400)  # a key older than this may come back, which is harmless
FAILURES_FOR_ALERT = 3
EMPTY_RUNS_FOR_ALERT = 3
DEFAULT_LOOKBACK = timedelta(days=7)  # a source's first run reads a week back


@dataclass
class SourceState:
    """One source between runs."""

    last_success: date | None = None
    failures: int = 0
    last_error: str | None = None
    empty_runs: int = 0  # consecutive good runs without items
    ever_had_items: bool = False
    known: dict[str, str] = field(default_factory=dict[str, str])


@dataclass
class RunState:
    """Everything the watch remembers: sources, seen keys and the last wage proposed."""

    last_run: date | None = None
    sources: dict[str, SourceState] = field(default_factory=dict[str, SourceState])
    seen: dict[str, date] = field(default_factory=dict[str, date])  # watch key -> first seen
    wage_year_proposed: int | None = None

    def source(self, name: str) -> SourceState:
        """The state of a source, created empty the first time."""
        return self.sources.setdefault(name, SourceState())

    def since(self, name: str, today: date) -> date:
        """The first day a source should read: the day after its last good run, else a week
        back. Never after today: a second run on the same day reads today again (Tavily refuses
        a start date in the future)."""
        last = self.source(name).last_success
        if last is None:
            return today - DEFAULT_LOOKBACK
        return min(last + timedelta(days=1), today)

    def prune(self, today: date) -> None:
        """Forget keys first seen more than SEEN_RETENTION ago."""
        cutoff = today - SEEN_RETENTION
        self.seen = {key: day for key, day in self.seen.items() if day >= cutoff}


def record_success(state: SourceState, today: date, items: int, known: dict[str, str]) -> bool:
    """Update a source after a good run. Returns whether it just reached EMPTY_RUNS_FOR_ALERT
    empty runs while it used to bring items (its markup or filter may have changed)."""
    state.last_success = today
    state.failures = 0
    state.last_error = None
    state.known = known
    if items:
        state.ever_had_items = True
        state.empty_runs = 0
        return False
    state.empty_runs += 1
    return state.ever_had_items and state.empty_runs == EMPTY_RUNS_FOR_ALERT


def record_failure(state: SourceState, error: str) -> bool:
    """Update a source after a failed run. Returns whether it just reached
    FAILURES_FOR_ALERT consecutive failures, so the alert is raised once."""
    state.failures += 1
    state.last_error = error[:500]
    return state.failures == FAILURES_FOR_ALERT
