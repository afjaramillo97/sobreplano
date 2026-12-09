"""Ingest the regulations corpus (SPEC 15a): python -m sobreplano.interface.cli.ingest_regulations.

By default a dry run: it reads corpus/, fetches every official source, checks that each
transcription's words appear in its source, and prints what would change. Nothing is written
and nothing is embedded. --apply writes the changes, embedding only new or changed text.
--check reports sources whose fingerprint changed and documents due for review, and writes
nothing. See docs/regulations.md.
"""

import argparse
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy.orm import Session

from sobreplano.application.ingest_regulations import (
    RegulationIngester,
    describe,
    plan_ingest,
)
from sobreplano.domain.errors import EmbeddingError, FetchError, SourceCheckError
from sobreplano.domain.ports import RegulationCorpusRepository
from sobreplano.domain.regulations import (
    MIN_WORDS_FOUND,
    CorpusDocument,
    PassageVersion,
    StoredDocument,
    needs_review,
    split_passage,
    words_found_ratio,
)
from sobreplano.domain.scraping import FetchedFile
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.db.llm_usage_repository import SqlLlmUsageRepository
from sobreplano.infrastructure.db.regulation_repository import SqlRegulationCorpusRepository
from sobreplano.infrastructure.regulations.corpus_files import (
    LoadedCorpus,
    LoadedDocument,
    SourceCheck,
    load_corpus,
)
from sobreplano.infrastructure.regulations.openai_embedder import build_embedder
from sobreplano.infrastructure.regulations.source_text import source_sha256, source_text
from sobreplano.infrastructure.regulations.tls import official_sources_context
from sobreplano.infrastructure.scraping.http_fetcher import HttpFetcher
from sobreplano.infrastructure.settings import Settings, load_settings

BOGOTA = ZoneInfo("America/Bogota")
MIN_SOURCE_WORDS = 50  # fewer means a scanned PDF without a text layer
DEFAULT_CORPUS = Path("corpus")


class SourceFetcher(Protocol):
    """What the ingestion needs from an HTTP fetcher."""

    def fetch_file(self, url: str) -> FetchedFile: ...  # FetchError


@dataclass(frozen=True)
class FetchedSource:
    """An official source after download: its fingerprint and, if extracted, its text."""

    sha256: str
    text: str | None


def fetch_sources(
    fetcher: SourceFetcher, corpus: LoadedCorpus
) -> tuple[dict[str, FetchedSource], list[str]]:
    """Download every distinct official source once. Returns the sources and the problems."""
    checks: dict[str, SourceCheck] = {}
    for loaded in corpus.documents:
        if loaded.source is not None:
            checks.setdefault(loaded.source.url, loaded.source)
        for version in loaded.versions:
            if version.check is not None:
                checks.setdefault(version.check.url, version.check)
    sources: dict[str, FetchedSource] = {}
    problems: list[str] = []
    for url, check in checks.items():
        try:
            fetched = fetcher.fetch_file(url)
            if fetched.status != 200:
                problems.append(f"{url}: HTTP {fetched.status}")
                continue
            text = source_text(fetched.content, check.format)
        except (FetchError, SourceCheckError) as error:
            problems.append(f"{url}: {error}")
            continue
        sources[url] = FetchedSource(sha256=source_sha256(fetched.content, text), text=text)
    return sources, problems


def check_transcriptions(corpus: LoadedCorpus, sources: dict[str, FetchedSource]) -> list[str]:
    """Problems with transcriptions whose words are missing from their official sources.

    A version is compared with its own source plus those of the earlier versions of the same
    article: an amending decree may restate only the part it changes. A source whose text is
    not extracted (Word) is not compared; its hash is still kept.
    """
    problems: list[str] = []
    for loaded in corpus.documents:
        seen: dict[str, list[str]] = {}  # heading -> texts of the sources so far
        ordered = sorted(loaded.versions, key=lambda v: (v.passage.heading, v.passage.version))
        for version in ordered:
            if version.check is None or version.check.url not in sources:
                continue
            text = sources[version.check.url].text
            if text is None:
                continue
            texts = seen.setdefault(version.passage.heading, [])
            if len(text.split()) >= MIN_SOURCE_WORDS:
                texts.append(text)
            if not texts:
                continue  # a scan without a text layer: reported by unchecked_sources
            ratio = words_found_ratio(version.passage.text, "\n".join(texts))
            if ratio < MIN_WORDS_FOUND:
                problems.append(
                    f"{loaded.document.slug}, {version.passage.heading} "
                    f"v{version.passage.version}: only {ratio:.0%} of its words are in "
                    f"{version.check.url}"
                )
    return problems


def unchecked_sources(sources: dict[str, FetchedSource]) -> list[str]:
    """Sources whose words cannot be compared: Word files and scans without a text layer."""
    return sorted(
        url
        for url, source in sources.items()
        if source.text is None or len(source.text.split()) < MIN_SOURCE_WORDS
    )


def corpus_documents(
    corpus: LoadedCorpus, sources: dict[str, FetchedSource], today: date
) -> list[CorpusDocument]:
    """The manifest as the planner wants it: source fingerprints and passages in parts."""
    documents: list[CorpusDocument] = []
    for loaded in corpus.documents:
        source = sources.get(loaded.source.url) if loaded.source is not None else None
        documents.append(
            CorpusDocument(
                document=loaded.document,
                source_sha256=source.sha256 if source is not None else None,
                retrieved_on=today if source is not None else None,
                passages=tuple(_parts(loaded)),
            )
        )
    return documents


def check_report(
    corpus: LoadedCorpus,
    sources: dict[str, FetchedSource],
    stored: dict[str, StoredDocument],
    today: date,
) -> list[str]:
    """Lines for --check: changed source fingerprints and documents due for review."""
    lines: list[str] = []
    for loaded in corpus.documents:
        slug = loaded.document.slug
        if loaded.source is not None and loaded.source.url in sources:
            known = stored[slug].source_sha256 if slug in stored else None
            if known is not None and known != sources[loaded.source.url].sha256:
                lines.append(f"{slug}: the source changed since the last ingestion")
        if needs_review(loaded.document, today):
            lines.append(f"{slug}: review was due on {loaded.document.review_by}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: 0 when done (or nothing to report), 1 on a problem with the corpus or its
    sources (or, with --check, something to review), 2 on bad configuration."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="write the changes and embed")
    mode.add_argument("--check", action="store_true", help="report changed sources only")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    try:
        settings = load_settings()
        corpus = load_corpus(args.corpus)
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    except SourceCheckError as error:
        print(f"corpus error: {error}")
        return 1

    today = datetime.now(BOGOTA).date()
    with HttpFetcher(verify=official_sources_context()) as fetcher:
        sources, problems = fetch_sources(fetcher, corpus)
    problems += check_transcriptions(corpus, sources)
    unchecked = unchecked_sources(sources)
    if unchecked:
        _print("not compared word by word (review these transcriptions by eye)", unchecked)
    if problems:
        _print("problems", problems)
        return 1

    session_factory = create_session_factory(create_db_engine(settings.database_url))
    with session_factory() as session:
        repository = SqlRegulationCorpusRepository(session)
        stored = repository.stored_documents()
        if args.check:
            report = check_report(corpus, sources, stored, today)
            _print("to review", report or ["nothing: every source matches and no review is due"])
            return 1 if report else 0
        return _ingest(settings, repository, session, corpus, sources, stored, today, args.apply)


def _ingest(
    settings: Settings,
    repository: RegulationCorpusRepository,
    session: Session,
    corpus: LoadedCorpus,
    sources: dict[str, FetchedSource],
    stored: dict[str, StoredDocument],
    today: date,
    apply: bool,
) -> int:
    plan = plan_ingest(
        corpus_documents(corpus, sources, today),
        corpus.wages,
        stored,
        repository.stored_wages(),
        settings.embedding_model,
    )
    _print("plan", list(describe(plan)) or ["nothing changes"])
    print(f"passages to embed: {plan.passages_to_embed} with {settings.embedding_model}")
    if not apply:
        print("dry run: nothing was written; use --apply to write")
        return 0
    if not plan.has_changes:
        return 0
    try:
        ingester = RegulationIngester(
            repository, build_embedder(settings), SqlLlmUsageRepository(session)
        )
        result = ingester.apply(plan)
    except EmbeddingError as error:
        session.rollback()
        print(f"embedding failed, nothing written: {error}")
        return 1
    session.commit()
    print(
        f"written: {result.passages_written} passages, deleted: {result.passages_deleted}, "
        f"embedded: {result.embedded} ({result.embedding_tokens} tokens)"
    )
    return 0


def _parts(loaded: LoadedDocument) -> Iterable[PassageVersion]:
    for version in loaded.versions:
        passage = version.passage
        for index, text in enumerate(split_passage(passage.text), start=1):
            yield PassageVersion(
                heading=passage.heading,
                version=passage.version,
                part=index,
                text=text,
                valid_from=passage.valid_from,
                valid_to=passage.valid_to,
                amended_by=passage.amended_by,
                source_url=passage.source_url,
            )


def _print(title: str, lines: Sequence[str]) -> None:
    print(f"{title}:")
    for line in lines:
        print(f"  {line}")


if __name__ == "__main__":
    raise SystemExit(main())
