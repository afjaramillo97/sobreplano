"""Eval of the corpus watch's filter and classifier (SPEC 15c): recall first, noise bounded.

Each labelled item goes through is_noise and, if it survives, the classifier, exactly as in a
run. A relevant item that does not reach an action is a miss; an irrelevant one that does is a
false issue. The bar: every relevant item found, and at most 5 false issues per 100 items.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import ClassificationError
from sobreplano.domain.ports import Classifier
from sobreplano.domain.watch import (
    NEW_DOCUMENT,
    Classification,
    CorpusEntry,
    ItemKind,
    WatchItem,
    is_noise,
)
from sobreplano.evals.report import CostCap, UsageTotals, percent

ITEMS = Path("evals/watch/items.jsonl")
MAX_FALSE_ISSUES_PER_100 = 5.0


@dataclass(frozen=True)
class WatchCase:
    """A labelled item: whether it should reach an action and what it touches."""

    id: str
    item: WatchItem
    relevant: bool
    affects: tuple[str, ...]
    why: str


@dataclass(frozen=True)
class CaseResult:
    """What the pipeline did with one case."""

    case: WatchCase
    filtered: bool
    classification: Classification | None
    error: str | None = None

    @property
    def candidate(self) -> bool:
        """Whether the item reached an action. A failed classification counts as one, as in
        a run, which opens the issue anyway rather than lose a norm."""
        if self.filtered:
            return False
        if self.classification is None:
            return True
        return self.classification.is_candidate

    @property
    def affects_ok(self) -> bool:
        """Whether every labelled corpus slug is among the predicted ones ("new" aside)."""
        wanted = {slug for slug in self.case.affects if slug != NEW_DOCUMENT}
        if self.classification is None:
            return not wanted
        return wanted <= set(self.classification.affects)


@dataclass
class WatchEvalReport:
    """Totals of a run over the labelled set."""

    model: str
    results: list[CaseResult] = field(default_factory=list[CaseResult])
    usage: UsageTotals = field(default_factory=UsageTotals)
    stopped_by_cost: bool = False

    @property
    def relevant(self) -> list[CaseResult]:
        """Cases labelled relevant."""
        return [r for r in self.results if r.case.relevant]

    @property
    def missed(self) -> list[CaseResult]:
        """Relevant cases that reached no action."""
        return [r for r in self.relevant if not r.candidate]

    @property
    def false_issues(self) -> list[CaseResult]:
        """Irrelevant cases that would open an issue."""
        return [r for r in self.results if not r.case.relevant and r.candidate]

    @property
    def recall(self) -> float:
        """Share of relevant cases found; 1.0 with none."""
        relevant = self.relevant
        return 1.0 if not relevant else (len(relevant) - len(self.missed)) / len(relevant)

    @property
    def precision(self) -> float:
        """Share of candidates that were relevant; 1.0 with none."""
        candidates = [r for r in self.results if r.candidate]
        if not candidates:
            return 1.0
        return sum(r.case.relevant for r in candidates) / len(candidates)

    @property
    def false_issues_per_100(self) -> float:
        """False issues per 100 items of the set."""
        return 100 * len(self.false_issues) / len(self.results) if self.results else 0.0

    @property
    def passed(self) -> bool:
        """Recall 100 % and at most MAX_FALSE_ISSUES_PER_100, over the whole set."""
        return (
            not self.stopped_by_cost
            and not self.missed
            and self.false_issues_per_100 <= MAX_FALSE_ISSUES_PER_100
        )

    def to_json(self) -> dict[str, Any]:
        """Plain values for the JSON report."""
        return {
            "model": self.model,
            "items": len(self.results),
            "filtered": sum(r.filtered for r in self.results),
            "recall": self.recall,
            "precision": self.precision,
            "false_issues_per_100": self.false_issues_per_100,
            "affects_ok": sum(r.affects_ok for r in self.relevant),
            "passed": self.passed,
            "stopped_by_cost": self.stopped_by_cost,
            "usage": self.usage.to_json(),
            "cases": [
                {
                    "id": r.case.id,
                    "relevant": r.case.relevant,
                    "filtered": r.filtered,
                    "candidate": r.candidate,
                    "predicted": r.classification.relevant.value if r.classification else None,
                    "affects": list(r.classification.affects) if r.classification else [],
                    "summary": r.classification.summary if r.classification else None,
                    "error": r.error,
                }
                for r in self.results
            ],
        }

    def to_markdown(self, day: date, commit: str | None) -> str:
        """A short report for people: the numbers, the misses and the false issues."""
        relevant = self.relevant
        lines = [
            f"# Corpus watch classifier, {day.isoformat()}",
            "",
            f"Model `{self.model}`, commit `{commit or 'unknown'}`.",
            "",
            "| | Value | Bar |",
            "| --- | --- | --- |",
            f"| Items | {len(self.results)} ({sum(r.filtered for r in self.results)} filtered) | |",
            f"| Recall | {percent(len(relevant) - len(self.missed), len(relevant))} | 100 % |",
            f"| Precision | {self.precision:.1%} | report only |",
            f"| False issues per 100 items | {self.false_issues_per_100:.1f} | at most "
            f"{MAX_FALSE_ISSUES_PER_100:.0f} |",
            f"| Affected documents right | {sum(r.affects_ok for r in relevant)}/{len(relevant)}"
            " | report only |",
            f"| Cost | {self.usage.cost_usd:.4f} USD, {self.usage.calls} calls | |",
            f"| Passed | {'yes' if self.passed else 'no'} | |",
            "",
        ]
        for title, cases in (("Missed", self.missed), ("False issues", self.false_issues)):
            lines.append(f"## {title}")
            lines.append("")
            lines += [
                f"- {r.case.id} {r.case.item.title}: {r.case.why}"
                + (f" (model: {r.classification.summary})" if r.classification else "")
                for r in cases
            ] or ["- none"]
            lines.append("")
        return "\n".join(lines)


def load_cases(path: Path = ITEMS) -> list[WatchCase]:
    """The labelled items, one JSON object per line.

    Raises:
        ValueError: if a line is not valid JSON or an item breaks WatchItem's rules.
    """
    cases: list[WatchCase] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        data = json.loads(line)
        raw, label = data["item"], data["label"]
        item = WatchItem(
            source=raw["source"],
            external_id=raw["external_id"],
            kind=ItemKind(raw["kind"]),
            title=raw["title"],
            url=raw["url"],
            number=raw.get("number"),
            issued_on=date.fromisoformat(raw["issued_on"]) if raw.get("issued_on") else None,
            entity=raw.get("entity"),
            excerpt=raw.get("excerpt", ""),
        )
        cases.append(
            WatchCase(
                id=data["id"],
                item=item,
                relevant=bool(label["relevant"]),
                affects=tuple(label.get("affects", ())),
                why=label.get("why", ""),
            )
        )
    return cases


def run_watch_eval(
    cases: Sequence[WatchCase],
    classifier: Classifier,
    corpus: Sequence[CorpusEntry],
    cap: CostCap,
) -> WatchEvalReport:
    """Filter and classify every case, stopping (and failing) if the cost cap is passed."""
    report = WatchEvalReport(model=classifier.model)
    for case in cases:
        if cap.exceeded:
            report.stopped_by_cost = True
            break
        if is_noise(case.item):
            report.results.append(CaseResult(case, filtered=True, classification=None))
            continue
        try:
            result = classifier.classify(case.item, corpus)
        except ClassificationError as error:
            report.results.append(CaseResult(case, False, None, error=str(error)))
            continue
        calls: list[LlmCall] = [result.call] if result.call is not None else []
        report.usage.add(calls)
        cap.add(calls)
        report.results.append(CaseResult(case, filtered=False, classification=result))
    return report
