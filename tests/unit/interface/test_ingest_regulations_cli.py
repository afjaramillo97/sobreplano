"""Unit tests for the ingestion CLI's steps: fetch, word check, parts and --check report."""

import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from sobreplano.domain.errors import FetchError
from sobreplano.domain.regulations import StoredDocument
from sobreplano.domain.scraping import FetchedFile
from sobreplano.infrastructure.regulations.corpus_files import load_corpus, transcription_path
from sobreplano.interface.cli.ingest_regulations import (
    FetchedSource,
    check_report,
    check_transcriptions,
    corpus_documents,
    fetch_sources,
    unchecked_sources,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "regulations"
FILES = {
    "https://example.gov.co/decreto-prueba.pdf": FIXTURES / "decreto-prueba.pdf",
    "https://example.gov.co/decreto-257.html": FIXTURES / "decreto-257.html",
}
TODAY = date(2026, 12, 9)


class FakeFetcher:
    def __init__(self, failing: str | None = None) -> None:
        self.failing = failing
        self.urls: list[str] = []

    def fetch_file(self, url: str) -> FetchedFile:
        self.urls.append(url)
        if url == self.failing:
            raise FetchError(f"GET {url} failed")
        return FetchedFile(url, 200, FILES[url].read_bytes(), "", datetime.now(UTC))


@pytest.fixture
def corpus_copy(tmp_path: Path) -> Path:
    shutil.copytree(FIXTURES / "corpus", tmp_path / "corpus")
    return tmp_path / "corpus"


def test_every_source_is_fetched_once() -> None:
    fetcher = FakeFetcher()
    sources, problems = fetch_sources(fetcher, load_corpus(FIXTURES / "corpus"))
    assert problems == []
    assert sorted(fetcher.urls) == sorted(FILES)  # the PDF serves the document and its v2
    assert sources["https://example.gov.co/decreto-prueba.pdf"].text is not None


def test_a_failed_source_is_a_problem_not_a_crash() -> None:
    url = "https://example.gov.co/decreto-257.html"
    sources, problems = fetch_sources(FakeFetcher(failing=url), load_corpus(FIXTURES / "corpus"))
    assert url not in sources
    assert problems == [f"{url}: GET {url} failed"]


def test_the_test_transcriptions_match_their_sources() -> None:
    corpus = load_corpus(FIXTURES / "corpus")
    sources, _ = fetch_sources(FakeFetcher(), corpus)
    assert check_transcriptions(corpus, sources) == []


def test_a_transcription_with_words_not_in_its_source_is_reported(corpus_copy: Path) -> None:
    path = transcription_path(corpus_copy, "decreto-prueba-2025", "Artículo de prueba", 2)
    path.write_text("La primera cuota podrá superar el noventa por ciento sin límite alguno.")
    corpus = load_corpus(corpus_copy)
    sources, _ = fetch_sources(FakeFetcher(), corpus)
    [problem] = check_transcriptions(corpus, sources)
    assert problem.startswith("decreto-prueba-2025, Artículo de prueba v2: only ")


def test_a_later_version_may_lean_on_the_source_of_an_earlier_one(corpus_copy: Path) -> None:
    # v2 restates v1's sentence about thirty percent: only v1's source (the HTML) has it.
    path = transcription_path(corpus_copy, "decreto-prueba-2025", "Artículo de prueba", 2)
    old = transcription_path(corpus_copy, "decreto-prueba-2025", "Artículo de prueba", 1)
    path.write_text(path.read_text() + "\n" + old.read_text())
    corpus = load_corpus(corpus_copy)
    sources, _ = fetch_sources(FakeFetcher(), corpus)
    assert check_transcriptions(corpus, sources) == []


def test_word_documents_and_scans_are_listed_as_unchecked() -> None:
    sources = {
        "https://a.gov.co/d.doc": FetchedSource("1", None),
        "https://a.gov.co/scan.pdf": FetchedSource("2", "   "),
        "https://a.gov.co/ok.html": FetchedSource("3", "palabra " * 60),
    }
    assert unchecked_sources(sources) == ["https://a.gov.co/d.doc", "https://a.gov.co/scan.pdf"]


def test_corpus_documents_carry_the_fingerprint_and_split_long_versions(corpus_copy: Path) -> None:
    path = transcription_path(corpus_copy, "decreto-prueba-2025", "Artículo de prueba", 2)
    path.write_text("\n\n".join([path.read_text().strip()] * 30))
    corpus = load_corpus(corpus_copy)
    sources = {
        "https://example.gov.co/decreto-prueba.pdf": FetchedSource("sha-pdf", "texto"),
    }
    decree, ficha = corpus_documents(corpus, sources, TODAY)
    assert (decree.source_sha256, decree.retrieved_on) == ("sha-pdf", TODAY)
    assert (ficha.source_sha256, ficha.retrieved_on) == (None, None)
    parts = [p.part for p in decree.passages if p.version == 2]
    assert parts == list(range(1, len(parts) + 1)) and len(parts) > 1
    assert {p.valid_from for p in decree.passages if p.version == 2} == {date(2025, 1, 3)}


def test_check_reports_changed_sources_and_due_reviews() -> None:
    corpus = load_corpus(FIXTURES / "corpus")
    decree = corpus.documents[0].document
    url = "https://example.gov.co/decreto-prueba.pdf"
    stored = {decree.slug: StoredDocument(decree, "old-sha", {})}
    sources = {url: FetchedSource("new-sha", "texto")}
    assert check_report(corpus, sources, stored, TODAY) == [
        "decreto-prueba-2025: the source changed since the last ingestion"
    ]
    assert check_report(corpus, {url: FetchedSource("old-sha", "t")}, stored, TODAY) == []
    late = date(2027, 2, 1)
    assert "decreto-prueba-2025: review was due on 2027-01-31" in check_report(
        corpus, {url: FetchedSource("old-sha", "t")}, stored, late
    )
    # A document never ingested has nothing to compare yet.
    assert check_report(corpus, sources, {}, TODAY) == []
