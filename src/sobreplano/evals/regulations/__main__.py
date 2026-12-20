"""Command line of the regulations evals (SPEC 15a): load the corpus, measure retrieval.

python -m sobreplano.evals.regulations prepare      # after `evals.advisor prepare`; paid
python -m sobreplano.evals.regulations retrieval    # paid: one embedding per question
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from sobreplano.application.ingest_regulations import RegulationIngester, plan_ingest
from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import EmbeddingError
from sobreplano.domain.ports import Embedder
from sobreplano.domain.regulations import SearchMode
from sobreplano.evals.advisor.database import (
    UnsafeEvalDatabaseError,
    check_local,
    eval_database_url,
)
from sobreplano.evals.regulations.corpus import eval_brackets, eval_corpus
from sobreplano.evals.regulations.retrieval import (
    load_retrieval_cases,
    run_retrieval,
    unknown_expectations,
)
from sobreplano.evals.report import CostCap, report_stem, write_report
from sobreplano.infrastructure.db.engine import create_db_engine
from sobreplano.infrastructure.db.llm_usage_repository import SqlLlmUsageRepository
from sobreplano.infrastructure.db.regulation_repository import SqlRegulationCorpusRepository
from sobreplano.infrastructure.db.regulation_search import SqlRegulationSearch
from sobreplano.infrastructure.regulations.openai_embedder import build_embedder
from sobreplano.infrastructure.settings import load_settings


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: 0 on success, 1 if retrieval misses its threshold, 2 if it cannot run."""
    parser = argparse.ArgumentParser(prog="python -m sobreplano.evals.regulations")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="load the corpus into the evals database (paid)")
    retrieval = commands.add_parser("retrieval", help="recall@6 and MRR per mode (paid)")
    retrieval.add_argument("--modes", default="vector,hybrid")
    retrieval.add_argument("--max-cost", type=Decimal, default=Decimal("0.05"))
    args = parser.parse_args(argv)

    settings = load_settings()
    try:
        url = check_local(eval_database_url()).render_as_string(hide_password=False)
        embedder = build_embedder(settings)
    except (UnsafeEvalDatabaseError, EmbeddingError, ValueError) as error:
        print(f"cannot run: {error}")
        return 2
    engine = create_db_engine(url)
    try:
        with Session(engine) as session:
            if args.command == "prepare":
                return _prepare(session, embedder)
            modes = [SearchMode(mode.strip()) for mode in args.modes.split(",")]
            return _retrieval(session, embedder, modes, CostCap(args.max_cost))
    finally:
        engine.dispose()


def _prepare(session: Session, embedder: Embedder) -> int:
    documents, wages = eval_corpus()
    repository = SqlRegulationCorpusRepository(session)
    plan = plan_ingest(
        documents,
        wages,
        repository.stored_documents(),
        repository.stored_wages(),
        embedder.model,
        eval_brackets(),
        repository.stored_brackets(),
    )
    result = RegulationIngester(repository, embedder, SqlLlmUsageRepository(session)).apply(plan)
    session.commit()
    print(
        f"evals corpus: {len(documents)} documents, {len(plan.brackets)} subsidy brackets, "
        f"{result.passages_written} passages written, "
        f"{result.embedded} embedded ({result.embedding_tokens} tokens)"
    )
    return 0


def _retrieval(session: Session, embedder: Embedder, modes: list[SearchMode], cap: CostCap) -> int:
    cases = load_retrieval_cases()
    documents, _ = eval_corpus()
    unknown = unknown_expectations(cases, documents)
    if unknown:
        print("expected passages missing from the corpus:", *unknown, sep="\n  ")
        return 2

    def count(call: LlmCall) -> None:
        cap.add([call])
        if cap.exceeded:
            raise RuntimeError(f"cost {cap.spent_usd} USD passed --max-cost {cap.max_cost_usd}")

    report = run_retrieval(cases, SqlRegulationSearch(session), embedder, modes, count)
    stem = report_stem("retrieval", embedder.model, datetime.now(UTC).date())
    path = write_report(stem, report.model_dump_json(indent=2), report.to_markdown())
    print(report.to_markdown())
    print(f"report: {path} (and .md)")
    return 0 if SearchMode.HYBRID not in modes or report.passed(SearchMode.HYBRID) else 1


if __name__ == "__main__":
    raise SystemExit(main())
