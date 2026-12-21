"""The corpus's own sources (SPEC 15c): `ingest_regulations --check` as a watch source.

It downloads every official source of the manifest, as the ingestion does, and compares each
fingerprint with the one the watch saw last time instead of the database's: the watch never
touches the database. A document whose review_by has come is an item too.
"""

from datetime import date
from pathlib import Path

from sobreplano.domain.errors import SourceCheckError, WatchSourceError
from sobreplano.domain.regulations import needs_review
from sobreplano.domain.watch import ItemKind, SourceResult, WatchItem, WatchMode, WatchRequest
from sobreplano.infrastructure.regulations.corpus_files import LoadedCorpus, load_corpus
from sobreplano.infrastructure.regulations.official_sources import SourceFetcher, fetch_sources
from sobreplano.infrastructure.watch.croma import funcion_publica_id

SOURCE = "check"


class CheckSource:
    """Changed fingerprints of the corpus's official sources and documents due for review."""

    name = SOURCE

    def __init__(self, fetcher: SourceFetcher, corpus_dir: Path) -> None:
        self._fetcher = fetcher
        self._corpus_dir = corpus_dir

    def runs_in(self, modes: frozenset[WatchMode]) -> bool:
        """Weekly runs only."""
        return WatchMode.WEEKLY in modes

    def collect(self, request: WatchRequest) -> SourceResult:
        """Fetch every source; known maps each URL to its fingerprint.

        A URL seen for the first time is a baseline. A source that cannot be fetched keeps its
        last fingerprint and is listed in the notes, so one slow host does not lose the rest.

        Raises:
            WatchSourceError: if the manifest cannot be read, or no source could be fetched.
        """
        try:
            corpus = load_corpus(self._corpus_dir)
        except SourceCheckError as error:
            raise WatchSourceError(f"check: {error}") from error
        sources, problems = fetch_sources(self._fetcher, corpus)
        if not sources and problems:
            raise WatchSourceError(f"check: no source could be fetched ({problems[0]})")
        known = dict(request.known)
        items: list[WatchItem] = []
        for loaded in corpus.documents:
            document = loaded.document
            urls = [loaded.source.url] if loaded.source is not None else []
            urls += [v.check.url for v in loaded.versions if v.check is not None]
            for url in dict.fromkeys(urls):
                if url not in sources:
                    continue
                sha = sources[url].sha256
                before = request.known.get(url)
                known[url] = sha
                if before is not None and before != sha:
                    items.append(_changed(document.slug, document.title, url, sha))
            if needs_review(document, request.today) and document.review_by is not None:
                items.append(
                    _review(document.slug, document.title, document.source_url, document.review_by)
                )
        return SourceResult(
            items=items,
            known=known,
            notes=[f"check: {len(sources)} sources", *problems],
        )


def _changed(slug: str, title: str, url: str, sha: str) -> WatchItem:
    return WatchItem(
        source=SOURCE,
        external_id=f"{slug}:source:{sha[:16]}",
        kind=ItemKind.REVIEW,
        title=f"{title}: su fuente oficial cambió",
        url=url,
        excerpt=(
            f"Documento del corpus: {slug}. La huella de la fuente oficial cambió desde la "
            "última revisión: compararla con la transcripción."
        ),
    )


def _review(slug: str, title: str, url: str, review_by: date) -> WatchItem:
    return WatchItem(
        source=SOURCE,
        external_id=f"{slug}:review:{review_by.isoformat()}",
        kind=ItemKind.REVIEW,
        title=f"{title}: revisión pendiente desde {review_by.isoformat()}",
        url=url,
        excerpt=f"Documento del corpus: {slug}. Su review_by ({review_by.isoformat()}) llegó.",
    )


def corpus_norm_ids(corpus: LoadedCorpus) -> list[tuple[str, str]]:
    """(slug, Función Pública id) of every manifest document whose source is there."""
    pairs: list[tuple[str, str]] = []
    for loaded in corpus.documents:
        norm_id = funcion_publica_id(loaded.document.source_url)
        if norm_id is not None:
            pairs.append((loaded.document.slug, norm_id))
    return pairs
