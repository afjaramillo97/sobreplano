"""Unit tests for the corpus watch eval: the labelled set, the filter on it and the metrics."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import ClassificationError
from sobreplano.domain.watch import (
    ChangeKind,
    Classification,
    CorpusEntry,
    Relevance,
    WatchItem,
    is_noise,
)
from sobreplano.evals.report import CostCap
from sobreplano.evals.watch import ITEMS, load_cases, run_watch_eval

CASES = load_cases(ITEMS)
CALL = LlmCall("openai:gpt-6-luna", 900, 80, Decimal("0.0001"), "v1")


class FakeClassifier:
    """Answers "yes" for the item ids it is given and "no" for the rest."""

    model = "fake:model"

    def __init__(self, yes: set[str], failing: set[str] | None = None) -> None:
        self.yes = yes
        self.failing = failing or set()
        self.seen: list[str] = []

    def classify(self, item: WatchItem, corpus: Sequence[CorpusEntry]) -> Classification:
        self.seen.append(item.external_id)
        if item.external_id in self.failing:
            raise ClassificationError("boom")
        relevant = Relevance.YES if item.external_id in self.yes else Relevance.NO
        return Classification(relevant, ("decreto-1077-2015",), ChangeKind.NEW_NORM, "x", 0.9, CALL)


def test_the_labelled_set_has_sixty_items_twenty_relevant() -> None:
    assert len(CASES) == 60
    assert sum(case.relevant for case in CASES) == 20
    assert len({case.id for case in CASES}) == 60


def test_the_filter_never_drops_a_relevant_item_of_the_set() -> None:
    dropped = [case for case in CASES if is_noise(case.item)]
    assert all(not case.relevant for case in dropped)
    assert len(dropped) == 20


def test_the_set_has_no_personal_data() -> None:
    text = " ".join(f"{case.item.title} {case.item.excerpt}" for case in CASES).lower()
    for marker in ("cédula", "identificad", "señora", "señor "):
        assert marker not in text


def test_a_perfect_classifier_passes() -> None:
    classifier = FakeClassifier({case.item.external_id for case in CASES if case.relevant})
    report = run_watch_eval(CASES, classifier, [], CostCap(Decimal(1)))
    assert report.recall == 1.0
    assert report.false_issues_per_100 == 0.0
    assert report.passed
    assert len(classifier.seen) == 40  # the filter spared 20 calls
    assert report.usage.calls == 40


def test_one_miss_fails_and_false_issues_are_counted() -> None:
    relevant = [case.item.external_id for case in CASES if case.relevant]
    irrelevant = [c.item.external_id for c in CASES if not c.relevant and not is_noise(c.item)]
    yes = set(relevant[1:]) | set(irrelevant[:3])
    report = run_watch_eval(CASES, FakeClassifier(yes), [], CostCap(Decimal(1)))
    assert [r.case.item.external_id for r in report.missed] == [relevant[0]]
    assert len(report.false_issues) == 3
    assert report.false_issues_per_100 == 5.0
    assert not report.passed
    assert report.precision == 19 / 22


def test_a_failed_classification_counts_as_a_candidate() -> None:
    relevant = {case.item.external_id for case in CASES if case.relevant}
    first = next(iter(relevant))
    report = run_watch_eval(
        CASES, FakeClassifier(relevant - {first}, failing={first}), [], CostCap(Decimal(1))
    )
    assert report.recall == 1.0
    assert any(r.error == "boom" for r in report.results)


def test_the_cost_cap_stops_and_fails_the_run() -> None:
    report = run_watch_eval(CASES, FakeClassifier(set()), [], CostCap(Decimal(0)))
    assert report.stopped_by_cost
    assert not report.passed


def test_the_markdown_report_lists_misses() -> None:
    report = run_watch_eval(CASES, FakeClassifier(set()), [], CostCap(Decimal(1)))
    markdown = report.to_markdown(date(2026, 12, 20), "abc123")
    assert "## Missed" in markdown
    assert "Decreto 0490 - 2023" in markdown
