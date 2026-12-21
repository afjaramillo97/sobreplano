"""Watch the regulations corpus (SPEC 15c): python -m sobreplano.interface.cli.watch_regulations.

--mode weekly reads every source (and, on the first Monday of the month, Croma's amendments
too); --mode daily looks only for the minimum wage decree and the cajas, from 15 December to 20
January; --mode monthly compares amendments. --dry-run opens nothing and keeps no state;
--since and --until make it a backtest. --today replays a run as of a past day: it reads up to
that day and acts, but keeps no state (the wage PR test of SPEC 15c). The report is JSON
(--report) and Markdown in the job summary. Nothing here touches the database. See
docs/regulations.md.
"""

import argparse
import json
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from sobreplano.application.watch_regulations import (
    MAX_CLASSIFIED_PER_RUN,
    RegulationWatch,
    WatchReport,
    WatchRun,
)
from sobreplano.domain.errors import (
    ClassificationError,
    SourceCheckError,
    WatchActionError,
    WatchSourceError,
)
from sobreplano.domain.ports import WatchActions, WatchSource
from sobreplano.domain.watch import SourceResult, WatchMode, WatchRequest, wage_year, windows
from sobreplano.infrastructure.regulations.corpus_files import LoadedCorpus, load_corpus
from sobreplano.infrastructure.regulations.tls import official_sources_context
from sobreplano.infrastructure.scraping.http_fetcher import HttpFetcher
from sobreplano.infrastructure.watch.check import CheckSource, corpus_norm_ids
from sobreplano.infrastructure.watch.classifier import build_classifier
from sobreplano.infrastructure.watch.corpus_index import corpus_index
from sobreplano.infrastructure.watch.croma import CromaClient, CromaSource
from sobreplano.infrastructure.watch.documents import PdfDocumentReader
from sobreplano.infrastructure.watch.dry_run import DryRunActions
from sobreplano.infrastructure.watch.github import GitHubActions
from sobreplano.infrastructure.watch.minvivienda import (
    MinViviendaConsultasSource,
    MinViviendaNormativaSource,
)
from sobreplano.infrastructure.watch.pages import page_sources
from sobreplano.infrastructure.watch.settings import WatchSettings, secret
from sobreplano.infrastructure.watch.state_store import JsonWatchState
from sobreplano.infrastructure.watch.tavily import TavilyClient, TavilySource
from sobreplano.infrastructure.watch.wage import SidnWageFinder

BOGOTA = ZoneInfo("America/Bogota")
DEFAULT_STATE = Path("state/state.json")
DEFAULT_CORPUS = Path("corpus")
# A backtest walks months back through every list.
BACKTEST_PAGES = {"Decreto": 10, "Circular": 10, "Resolución": 80}


class UnavailableSource:
    """A source that cannot be built (a missing key): it fails every run, so it is counted."""

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self._reason = reason

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Whenever its real source would: always, so the failure shows."""
        return True

    def collect(self, request: WatchRequest) -> SourceResult:
        """Always fails.

        Raises:
            WatchSourceError: always, with the reason.
        """
        raise WatchSourceError(f"{self.name}: {self._reason}")


def run_modes(mode: WatchMode, today: date) -> frozenset[WatchMode] | None:
    """The modes a run stands for, or None if the run should be skipped.

    Weekly adds monthly on the first Monday. Daily is skipped on Mondays, when the weekly run
    covers it. Monthly on its own compares amendments only.
    """
    due = windows(today)
    if mode is WatchMode.WEEKLY:
        return frozenset({WatchMode.WEEKLY} | ({WatchMode.MONTHLY} & due))
    if mode is WatchMode.DAILY and WatchMode.WEEKLY in due:
        return None
    return frozenset({mode})


def wage_already_known(corpus: LoadedCorpus, proposed: int | None, today: date) -> bool:
    """Whether the year the daily run looks for has its wage in the manifest or in a PR."""
    year = wage_year(today)
    return any(wage.year == year for wage in corpus.wages) or (
        proposed is not None and proposed >= year
    )


@dataclass(frozen=True)
class RunPlan:
    """How a run treats its dates: up to which day it reads, whether it acts, whether it keeps
    its state."""

    until: date | None
    dry_run: bool
    keeps_state: bool


def run_plan(today: date | None, until: date | None, dry_run: bool) -> RunPlan:
    """The plan of a run from its flags.

    --until alone is a backtest: a dry run. --today is a replay as of that day: it reads up to
    it (or to --until), acts unless --dry-run, and never keeps its state, which would make the
    next scheduled run read years back.
    """
    if today is not None:
        return RunPlan(until=until or today, dry_run=dry_run, keeps_state=False)
    dry = dry_run or until is not None
    return RunPlan(until=until, dry_run=dry, keeps_state=not dry)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: 0 when the run ends (failed sources are in the report), 2 on bad
    configuration."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", type=WatchMode, choices=list(WatchMode), required=True)
    parser.add_argument("--dry-run", action="store_true", help="open nothing, keep no state")
    parser.add_argument("--since", type=date.fromisoformat, help="first day (backtest)")
    parser.add_argument("--until", type=date.fromisoformat, help="last day (backtest)")
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        help="replay as of this day: read up to it and act, keep no state",
    )
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--report", type=Path, help="write the JSON report here")
    parser.add_argument(
        "--max-classified",
        type=int,
        default=MAX_CLASSIFIED_PER_RUN,
        help="model calls per run (a backtest needs more); each costs about 0.0003 USD",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    plan = run_plan(args.today, args.until, bool(args.dry_run))
    dry_run = plan.dry_run

    today: date = args.today or datetime.now(BOGOTA).date()
    try:
        settings = WatchSettings()
        corpus = load_corpus(args.corpus)
        classifier = build_classifier(secret(settings.openai_api_key), settings.watch_model)
        store = JsonWatchState(args.state)
        state = store.load()
    except (ValidationError, SourceCheckError, ClassificationError, ValueError) as error:
        print(f"bad configuration: {error}")
        return 2

    modes = run_modes(args.mode, today)
    if modes is None:
        print("skipped: the weekly run covers today")
        return 0
    if args.mode is WatchMode.DAILY and wage_already_known(corpus, state.wage_year_proposed, today):
        print(f"skipped: the {wage_year(today)} minimum wage is already known")
        return 0

    # A backtest or a replay: fixed pages and --check have no past.
    backtest = plan.until is not None
    try:
        actions: WatchActions = (
            DryRunActions()
            if dry_run
            else GitHubActions(
                secret(settings.watch_bot_token),
                settings.github_repository,
                today,
                settings.watch_model,
            )
        )
    except WatchActionError as error:
        print(f"bad configuration: {error}")
        return 2
    tavily = _tavily(settings)
    with HttpFetcher(verify=official_sources_context()) as fetcher:
        sources = _sources(settings, fetcher, corpus, args.corpus, backtest, tavily)
        watch = RegulationWatch(
            sources,
            classifier,
            corpus_index(corpus),
            actions,
            wage_finder=SidnWageFinder(fetcher, tavily),
            wages=corpus.wages,
            reader=PdfDocumentReader(fetcher),
        )
        run = WatchRun(
            modes,
            today,
            dry_run=dry_run,
            since=args.since,
            until=plan.until,
            max_classified=args.max_classified,
        )
        try:
            report = watch.run(run, state)
        except WatchActionError as error:
            # Without the list of issues a run could repeat them: fail, and GitHub mails it.
            print(f"cannot read the issues: {error}")
            return 1
    if plan.keeps_state:
        store.save(state)
    _write(report, args.report)
    return 0


def _tavily(settings: WatchSettings) -> TavilyClient | None:
    try:
        return TavilyClient(secret(settings.tavily_api_key))
    except WatchSourceError:
        return None


def _sources(
    settings: WatchSettings,
    fetcher: HttpFetcher,
    corpus: LoadedCorpus,
    corpus_dir: Path,
    backtest: bool,
    tavily: TavilyClient | None,
) -> list[WatchSource]:
    sources: list[WatchSource] = []
    try:
        sources.append(
            CromaSource(CromaClient(secret(settings.croma_api_key)), corpus_norm_ids(corpus))
        )
    except WatchSourceError as error:
        sources.append(UnavailableSource("croma", str(error)))
    pages = BACKTEST_PAGES if backtest else None
    sources.append(MinViviendaNormativaSource(fetcher, max_pages=pages))
    sources.append(MinViviendaConsultasSource(fetcher, max_pages=12 if backtest else 4))
    if not backtest:
        # A fixed page has no past: a backtest cannot see what it said then.
        sources.extend(page_sources(fetcher))
        sources.append(CheckSource(fetcher, corpus_dir))
    if tavily is not None:
        sources.append(TavilySource(tavily))
    else:
        sources.append(UnavailableSource("tavily", "TAVILY_API_KEY is not set"))
    return sources


def _write(report: WatchReport, path: Path | None) -> None:
    data = json.dumps(report.to_json(), ensure_ascii=False, indent=2)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data + "\n", encoding="utf-8")
    markdown = summary_markdown(report)
    print(markdown)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write(markdown + "\n")


def summary_markdown(report: WatchReport) -> str:
    """The job summary: counts, sources and candidates."""
    lines = [
        f"## Vigilancia de normas, {report.today.isoformat()} ({', '.join(report.modes)})"
        + (" — en seco" if report.dry_run else ""),
        "",
        f"Elementos: {report.collected} · ruido: {report.noise} ({report.noise_in_pdf} por su "
        f"PDF) · ya vistos: {report.already_seen} · PDF leídos: {report.pdfs_read} · "
        f"clasificados: {report.classified} · pospuestos: {report.deferred} · candidatos: "
        f"{len(report.candidates)} · costo: {report.cost_usd:.4f} USD",
        "",
        "| Fuente | Estado | Elementos | Créditos | Notas |",
        "| --- | --- | --- | --- | --- |",
    ]
    for source in report.sources:
        state = "ok" if source.ok else f"falla: {source.error}"
        notes = "; ".join(source.notes)[:300]
        lines.append(f"| {source.name} | {state} | {source.items} | {source.credits} | {notes} |")
    lines.append("")
    # The item was classified from the list's summary, as before the PDF was read.
    lines += [f"- PDF sin leer: {failure}" for failure in report.pdf_failures]
    for candidate in report.candidates:
        reading = candidate.classification
        detail = reading.summary if reading else f"sin clasificar ({candidate.error})"
        lines.append(f"- **{candidate.item.title}** ({candidate.key}): {detail}")
    lines += [f"- {action}" for action in report.actions]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
