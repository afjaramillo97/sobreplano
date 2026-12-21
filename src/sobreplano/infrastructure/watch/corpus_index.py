"""The corpus index the classifier reads (SPEC 15c): slug, title and headings of each document."""

from sobreplano.domain.watch import CorpusEntry
from sobreplano.infrastructure.regulations.corpus_files import LoadedCorpus


def corpus_index(corpus: LoadedCorpus) -> list[CorpusEntry]:
    """One entry per manifest document, with the distinct headings of its passages in order."""
    entries: list[CorpusEntry] = []
    for loaded in corpus.documents:
        headings = tuple(dict.fromkeys(v.passage.heading for v in loaded.versions))
        entries.append(CorpusEntry(loaded.document.slug, loaded.document.title, headings))
    return entries
