"""Download the official sources of the corpus once each: fingerprint and text (SPEC 15a).

Used by the ingestion (dry run, --apply, --check) and by the corpus watch (SPEC 15c), which
compares the fingerprints with the ones it saw last time.
"""

from dataclasses import dataclass
from typing import Protocol

from sobreplano.domain.errors import FetchError, SourceCheckError
from sobreplano.domain.scraping import FetchedFile
from sobreplano.infrastructure.regulations.corpus_files import LoadedCorpus, SourceCheck
from sobreplano.infrastructure.regulations.source_text import source_sha256, source_text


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
