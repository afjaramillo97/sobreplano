"""Command line of the corpus watch eval (SPEC 15c). Paid: one short call per item that passes
the filter, about 40 of the 60.

uv run --env-file .env python -m sobreplano.evals.watch [--model openai:gpt-6-luna]
"""

import argparse
import json
import os
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sobreplano.domain.errors import ClassificationError, SourceCheckError
from sobreplano.evals.report import CostCap, git_commit, report_stem, write_report
from sobreplano.evals.watch import ITEMS, load_cases, run_watch_eval
from sobreplano.infrastructure.regulations.corpus_files import load_corpus
from sobreplano.infrastructure.watch.classifier import DEFAULT_MODEL, build_classifier
from sobreplano.infrastructure.watch.corpus_index import corpus_index


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: 0 if the classifier passes, 1 if it does not, 2 if it cannot run."""
    parser = argparse.ArgumentParser(prog="python -m sobreplano.evals.watch")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--items", type=Path, default=ITEMS)
    parser.add_argument("--corpus", type=Path, default=Path("corpus"))
    parser.add_argument("--max-cost", type=Decimal, default=Decimal("0.10"))
    args = parser.parse_args(argv)
    try:
        classifier = build_classifier(os.environ.get("OPENAI_API_KEY"), args.model)
        corpus = corpus_index(load_corpus(args.corpus))
        cases = load_cases(args.items)
    except (ClassificationError, SourceCheckError, ValueError) as error:
        print(f"cannot run: {error}")
        return 2
    report = run_watch_eval(cases, classifier, corpus, CostCap(args.max_cost))
    today = datetime.now(UTC).date()
    path = write_report(
        report_stem("watch", args.model, today),
        json.dumps(report.to_json(), ensure_ascii=False, indent=2),
        report.to_markdown(today, git_commit()),
    )
    print(report.to_markdown(today, git_commit()))
    print(f"report: {path}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
