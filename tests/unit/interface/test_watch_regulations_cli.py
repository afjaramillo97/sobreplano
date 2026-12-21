"""Unit tests for the corpus watch CLI pieces: modes, the wage skip, state and the summary."""

from datetime import date
from pathlib import Path

import pytest

from sobreplano.application.watch_regulations import SourceReport, WatchReport
from sobreplano.domain.regulations import MinimumWage
from sobreplano.domain.watch import WatchMode
from sobreplano.domain.watch_state import RunState, SourceState
from sobreplano.infrastructure.regulations.corpus_files import LoadedCorpus
from sobreplano.infrastructure.watch.state_store import JsonWatchState
from sobreplano.interface.cli.watch_regulations import (
    RunPlan,
    run_modes,
    run_plan,
    summary_markdown,
    wage_already_known,
)

WAGE_2027 = MinimumWage(2027, 2_000_000, "Decreto X de 2026", "https://sidn.ramajudicial.gov.co/x")


@pytest.mark.parametrize(
    ("mode", "today", "expected"),
    [
        (WatchMode.WEEKLY, date(2026, 12, 14), {WatchMode.WEEKLY}),
        (WatchMode.WEEKLY, date(2027, 2, 1), {WatchMode.WEEKLY, WatchMode.MONTHLY}),
        (WatchMode.DAILY, date(2026, 12, 15), {WatchMode.DAILY}),
        (WatchMode.DAILY, date(2026, 12, 21), None),  # Monday: the weekly run covers it
        (WatchMode.MONTHLY, date(2027, 2, 1), {WatchMode.MONTHLY}),
    ],
)
def test_run_modes(mode: WatchMode, today: date, expected: set[WatchMode] | None) -> None:
    assert run_modes(mode, today) == (frozenset(expected) if expected is not None else None)


def test_the_daily_run_stops_once_the_wage_is_known() -> None:
    empty = LoadedCorpus(documents=(), wages=())
    with_2027 = LoadedCorpus(documents=(), wages=(WAGE_2027,))
    december = date(2026, 12, 20)
    assert not wage_already_known(empty, None, december)
    assert wage_already_known(with_2027, None, december)
    assert wage_already_known(empty, 2027, december)
    assert not wage_already_known(empty, 2026, december)


def test_state_round_trip(tmp_path: Path) -> None:
    store = JsonWatchState(tmp_path / "state" / "state.json")
    assert store.load() == RunState()
    state = RunState(
        last_run=date(2026, 12, 21),
        sources={
            "page:fna": SourceState(
                last_success=date(2026, 12, 21),
                failures=1,
                last_error="HTTP 503",
                empty_runs=2,
                ever_had_items=True,
                known={"sha256": "abc", "text": "Línea"},
            )
        },
        seen={"decreto-159-2026": date(2026, 12, 21)},
        wage_year_proposed=2027,
    )
    store.save(state)
    assert store.load() == state
    assert not (tmp_path / "state" / "state.tmp").exists()


def test_an_unknown_state_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text('{"format": 99}', encoding="utf-8")
    with pytest.raises(ValueError, match="format"):
        JsonWatchState(path).load()


def test_summary_markdown_lists_sources_and_failures() -> None:
    report = WatchReport(modes=["weekly"], today=date(2026, 12, 21), dry_run=True)
    report.sources = [
        SourceReport("minvivienda", ok=True, items=3, notes=["Decreto: 0 in 1 pages"]),
        SourceReport("page:fna", ok=False, error="HTTP 503"),
    ]
    markdown = summary_markdown(report)
    assert "en seco" in markdown
    assert "| minvivienda | ok | 3 | 0 |" in markdown
    assert "falla: HTTP 503" in markdown


@pytest.mark.parametrize(
    ("today", "until", "dry_run", "expected"),
    [
        # A scheduled or manual run: acts and keeps its state.
        (None, None, False, RunPlan(until=None, dry_run=False, keeps_state=True)),
        (None, None, True, RunPlan(until=None, dry_run=True, keeps_state=False)),
        # A backtest is always a dry run.
        (None, date(2026, 8, 31), False, RunPlan(date(2026, 8, 31), True, False)),
        # A replay reads up to its day and acts, but never keeps its state.
        (date(2023, 1, 5), None, False, RunPlan(date(2023, 1, 5), False, False)),
        (date(2023, 1, 5), date(2023, 1, 3), False, RunPlan(date(2023, 1, 3), False, False)),
        (date(2023, 1, 5), None, True, RunPlan(date(2023, 1, 5), True, False)),
    ],
)
def test_run_plan(today: date | None, until: date | None, dry_run: bool, expected: RunPlan) -> None:
    assert run_plan(today, until, dry_run) == expected
