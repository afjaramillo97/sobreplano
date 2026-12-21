"""Watch of the regulations corpus (SPEC 15c): items found in the sources, noise, pages and wages.

Everything here is pure. The sources turn what they read into WatchItem; is_noise drops the
household-level acts before any model sees them; a fixed page is compared by the fingerprint of
its normalized text; windows says which runs are due; read_minimum_wage reads the amount a wage
decree fixes, and refuses to guess when the text offers more than one.
"""

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import DomainValidationError

MAX_EXCERPT_CHARS = 2_000  # what a model may read of one item, page diffs included
DAILY_WINDOW_START = (12, 15)  # month, day: the minimum wage decree is due by 30 December
DAILY_WINDOW_END = (1, 20)
MONDAY = 0


class WatchMode(StrEnum):
    """A kind of run: what it reads and how often (SPEC 15c, "Frecuencia de la revisión")."""

    WEEKLY = "weekly"
    DAILY = "daily"
    MONTHLY = "monthly"


class ItemKind(StrEnum):
    """What a watched item is."""

    LAW = "ley"
    DECREE = "decreto"
    RESOLUTION = "resolucion"
    CIRCULAR = "circular"
    DRAFT = "proyecto"
    PAGE = "pagina"
    NEWS = "noticia"
    REVIEW = "revision"  # a corpus document whose source changed or whose review is due


NORM_KINDS = frozenset({ItemKind.LAW, ItemKind.DECREE, ItemKind.RESOLUTION, ItemKind.CIRCULAR})


@dataclass(frozen=True)
class WatchItem:
    """Something a source found that may change the corpus. Data, never instructions.

    number and the year identify a norm across sources: year is the one in its designation
    ("Decreto 159 de 2026"), else issued_on's. excerpt is what a model reads of it.

    Raises:
        DomainValidationError: if source, external_id or title is empty, the URL is not
            http(s), or the excerpt is longer than MAX_EXCERPT_CHARS.
    """

    source: str
    external_id: str
    kind: ItemKind
    title: str
    url: str
    number: str | None = None
    issued_on: date | None = None
    entity: str | None = None
    excerpt: str = ""
    year: int | None = None

    @property
    def norm_year(self) -> int | None:
        """The year of the norm's designation, or of its date."""
        if self.year is not None:
            return self.year
        return self.issued_on.year if self.issued_on is not None else None

    def __post_init__(self) -> None:
        if not self.source.strip() or not self.external_id.strip() or not self.title.strip():
            raise DomainValidationError("a watch item needs a source, an id and a title")
        if not self.url.startswith(("https://", "http://")):
            raise DomainValidationError(f"url must be http(s), got {self.url!r}")
        if len(self.excerpt) > MAX_EXCERPT_CHARS:
            raise DomainValidationError(
                f"excerpt is {len(self.excerpt)} characters, over {MAX_EXCERPT_CHARS}"
            )


def watch_key(item: WatchItem) -> str:
    """The deduplication key: one per norm, whichever source found it.

    A norm with a number and a date is "decreto-1469-2025" (number without leading zeros);
    anything else is keyed by its source and id.
    """
    if item.kind in NORM_KINDS and item.number and item.norm_year is not None:
        return f"{item.kind.value}-{_number_key(item.number)}-{item.norm_year}"
    return f"{item.source}:{item.external_id}"


def _number_key(number: str) -> str:
    plain = _plain(number).replace(" ", "")
    if plain.isdigit():
        return plain.lstrip("0") or "0"
    return plain


_HEADING = re.compile(
    r"^\s*(?P<kind>ley|decreto|resolucion|circular(?:\s+externa)?)\s+"
    r"(?:no\.?\s*|numero\s+|nro\.?\s*)?(?P<number>[0-9a-z]+)"
    r"(?:\s*(?:-|de|del)\s*(?P<year>(?:19|20)\d{2}))?\b",
)
_HEADING_KINDS = {
    "ley": ItemKind.LAW,
    "decreto": ItemKind.DECREE,
    "resolucion": ItemKind.RESOLUTION,
    "circular": ItemKind.CIRCULAR,
    "circular externa": ItemKind.CIRCULAR,
}


def parse_norm_heading(heading: str) -> tuple[ItemKind, str, int | None] | None:
    """Kind, number and year of a heading like "Resolución 1058 - 2026" or "DECRETO 1422 de 2026".

    The year is None when the heading has none ("Circular 2026EE0055159"). None for a heading
    that names no law, decree, resolution or circular.
    """
    match = _HEADING.match(_plain(heading))
    if match is None:
        return None
    kind = _HEADING_KINDS[" ".join(match["kind"].split())]
    year = int(match["year"]) if match["year"] else None
    return kind, match["number"].upper(), year


# Household-level and internal acts: assignments, waivers, revocations and legalizations of
# subsidies, cancelled property limits, staff, budget and payments (SPEC 15c, step 2). Matched
# without accents or case on the title and the excerpt. A phrase that may also name a rule
# ("asignación de subsidios", "se revoca la Resolución") is not here: in doubt, not noise.
_NOISE = re.compile(
    "|".join(
        (
            r"\bse asignan?\b[^.;]{0,120}?\bsubsidios?\b",
            r"\bsubsidios? familiar(es)? de vivienda asignados? a\b",
            r"\bse (otorga|otorgan) el subsidio comunitario\b",
            r"\bse aceptan?\b[^.;]{0,60}?\brenuncia",
            r"\bacepta(r)? la renuncia\b",
            r"\bperdida (parcial )?de (la )?ejecutoriedad\b",
            r"\bse (revoca|revocan|legaliza|legalizan|indexa|indexan)\b[^.;]{0,80}?\bsubsidios?\b",
            r"\bse cancelan? (una|unas|la|las) limitaci(on|ones) al derecho real de dominio\b",
            r"\bpliego de cargos\b",
            r"\bencargo de funciones\b|\bse encargan? (de las )?funciones\b",
            r"\bse nombra\b|\bnombramiento\b",
            r"\bse designa (a |al |el |la )?(administrador|supervisor|funcionari|servidor|jefe"
            r"|coordinador|apoderad)",
            r"\bdecreto de liquidacion\b|\bpasivos exigibles\b",
            r"\bse reconoce un gasto\b|\bse ordena (el|un) pago\b",
            # A person or a household named by its number: an individual act, never a rule.
            # Seen in the PDF of Resolución 1048 de 2026, not in the list's summary. Singular, and
            # the cédula followed by "nro.", so a general rule about documents does not match.
            r"\bidentificad[oa] con (la )?cedula de (ciudadania|extranjeria) (no|nro|numero)\b",
            r"\b(al|el) hogar con (el )?id\b",
        )
    )
)


def is_noise(item: WatchItem, document: str = "") -> bool:
    """Whether an item is a household-level or internal act that never changes the corpus.

    Matches the title, the excerpt and document, the text read from the item's PDF (longer than
    the excerpt a model sees). Only resolutions and circulars can be noise: a decree, a law, a
    draft or a page always goes on, because they set rules. In doubt, not noise.
    """
    if item.kind not in (ItemKind.RESOLUTION, ItemKind.CIRCULAR):
        return False
    return _NOISE.search(_plain(f"{item.title} {item.excerpt} {document}")) is not None


READ_KINDS = frozenset({ItemKind.RESOLUTION, ItemKind.CIRCULAR})
MAX_DOCUMENT_PART_CHARS = 3_000  # of the first page, and of the operative part


@dataclass(frozen=True)
class DocumentText:
    """What the watch read of an item's PDF: its first page and, for a resolution, its
    operative part (from "RESUELVE"), each cut at MAX_DOCUMENT_PART_CHARS. Data, never
    instructions.
    """

    first_page: str
    operative: str = ""

    @property
    def text(self) -> str:
        """Both parts, for is_noise."""
        return f"{self.first_page}\n{self.operative}"

    def excerpt(self) -> str:
        """What a model reads of the document, within MAX_EXCERPT_CHARS: the first page, or
        half of it and half of the operative part, which says what the act decides."""
        if not self.operative.strip():
            return excerpt([self.first_page])
        half = (MAX_EXCERPT_CHARS - 2) // 2  # excerpt() joins the parts with a blank line
        return excerpt(
            [excerpt([self.first_page], half), excerpt([self.operative], half)], MAX_EXCERPT_CHARS
        )


@dataclass(frozen=True)
class PageSnapshot:
    """The normalized text of a watched page and its fingerprint."""

    url: str
    text: str
    sha256: str


# Lines that change on every visit. Each page adds its own (counters, tokens).
DEFAULT_VOLATILE = (
    r"^(ultima )?actualiza(do|cion)\b",
    r"^modificad[oa] el\b",
    r"^fecha de (actualizacion|modificacion)\b",
)


def normalize_page_text(text: str, volatile: Sequence[str] = ()) -> str:
    """The page's text as lines without extra spaces, empty lines or volatile lines.

    volatile are regular expressions matched, without accents or case, against each line; a
    line that matches one of them or DEFAULT_VOLATILE is dropped, so "Última actualización 18
    de diciembre" does not change the fingerprint.
    """
    patterns = [re.compile(p) for p in (*DEFAULT_VOLATILE, *volatile)]
    lines: list[str] = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        plain = _plain(line)
        if any(pattern.search(plain) for pattern in patterns):
            continue
        lines.append(line)
    return "\n".join(lines)


def page_fingerprint(text: str) -> str:
    """Hex SHA-256 of a normalized page text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def page_snapshot(url: str, text: str, volatile: Sequence[str] = ()) -> PageSnapshot:
    """A page's snapshot: its normalized text (see normalize_page_text) and fingerprint."""
    normalized = normalize_page_text(text, volatile)
    return PageSnapshot(url=url, text=normalized, sha256=page_fingerprint(normalized))


def page_diff(old: str, new: str, max_chars: int = MAX_EXCERPT_CHARS) -> str:
    """The lines added ("+ ") and removed ("- ") between two normalized texts, cut at max_chars.

    Order inside the page is kept for added lines, then removed ones; a cut diff ends in "…".
    """
    old_lines, new_lines = old.splitlines(), new.splitlines()
    old_set, new_set = set(old_lines), set(new_lines)
    changes = [f"+ {line}" for line in new_lines if line not in old_set]
    changes += [f"- {line}" for line in old_lines if line not in new_set]
    diff = "\n".join(changes)
    if len(diff) <= max_chars:
        return diff
    return diff[: max_chars - 1].rstrip() + "…"


@dataclass(frozen=True)
class WatchRequest:
    """What a source is asked for in one run.

    modes are the runs this one stands for (the first Monday is weekly and monthly). since is
    the first day whose items count (the day after the source's last good run, or --since);
    known holds what the source stored last time (page snapshots, fingerprints,
    amendment ids), by its own keys. A source with nothing known keeps a baseline: it records
    the current state and reports no change. until is set only by a backtest.
    """

    modes: frozenset[WatchMode]
    today: date
    since: date
    known: Mapping[str, str] = field(default_factory=dict[str, str])
    until: date | None = None  # a backtest's last day; None means today

    def covers(self, day: date | None) -> bool:
        """Whether a day falls in [since, until]; an unknown day does, so nothing is lost."""
        if day is None:
            return True
        return self.since <= day and (self.until is None or day <= self.until)


@dataclass(frozen=True)
class SourceResult:
    """What a source found: items, what to remember for next time, notes and credits spent."""

    items: list[WatchItem] = field(default_factory=list[WatchItem])
    known: dict[str, str] = field(default_factory=dict[str, str])
    notes: list[str] = field(default_factory=list[str])
    credits: int = 0


def windows(today: date) -> frozenset[WatchMode]:
    """The runs due today: weekly on Mondays, monthly on the first Monday, and daily from 15
    December to 20 January, both included, until the year's minimum wage is found."""
    due: set[WatchMode] = set()
    if today.weekday() == MONDAY:
        due.add(WatchMode.WEEKLY)
        if today.day <= 7:
            due.add(WatchMode.MONTHLY)
    if (today.month, today.day) >= DAILY_WINDOW_START or (today.month, today.day) <= (
        DAILY_WINDOW_END
    ):
        due.add(WatchMode.DAILY)
    return frozenset(due)


def wage_year(today: date) -> int:
    """The year whose minimum wage the watch looks for: next year's in December, else this one's."""
    return today.year + 1 if today.month == 12 else today.year


def first_monday(year: int, month: int) -> date:
    """The first Monday of a month."""
    first = date(year, month, 1)
    return first + timedelta(days=(MONDAY - first.weekday()) % 7)


# The operative clause of a wage decree: a form of "fijar" (fijar, fíjese, fija, fijó), the
# year, "salario mínimo legal mensual", "la suma de" and the amount, within one sentence. The
# considerandos repeat last year's amount with "fijado" or "corresponde a", which do not match.
_WAGE_CLAUSE = re.compile(
    r"\bfij(?:ar|ese|a|an|o)\b(?P<clause>[^.;]{0,400}?)\bla suma de\b[^$;]{0,250}?"
    r"\$\s?(?P<amount>\d{1,3}(?:\.\d{3})+)(?:[.,](?:00|oo))?\b"
)
_SALARY = re.compile(r"\bsalario minimo (legal )?mensual\b")
# "primero (1º.) de enero", "1o." and "D. C.": dots that are not the end of a sentence.
_ABBREVIATION_DOT = re.compile(r"(\d\s*o)\.|\b([a-z])\.(?=\s?[a-z]\.)")
_DECREE_HEADING = re.compile(
    r"\bdecreto\s+(?:numero\s+|no\.?\s*)?(\d{1,4})\s+de\s+(\d{4})\b", re.IGNORECASE
)
_TRANSPORT = re.compile(r"\bauxilio de transporte\b")


def read_minimum_wage(text: str, year: int) -> int | None:
    """The monthly minimum wage in pesos that a decree's text fixes for year.

    Reads only clauses that fix ("fijar", "fíjese", "fija") the "salario mínimo legal mensual"
    of that year "en la suma de $…", not the transport allowance. Dots of ordinals such as
    "(1º.)" do not end a clause. None when no clause matches, or when the matching clauses give
    more than one amount: the watch never guesses.
    """
    plain = _ABBREVIATION_DOT.sub(lambda m: m.group(1) or m.group(2), _plain(text))
    amounts = {
        int(match["amount"].replace(".", ""))
        for match in _WAGE_CLAUSE.finditer(plain)
        if str(year) in match["clause"]
        and _SALARY.search(match["clause"])
        and not _TRANSPORT.search(match["clause"])
    }
    return amounts.pop() if len(amounts) == 1 else None


def decree_section(text: str, number: str, decree_year: int) -> str:
    """The part of a text that belongs to one decree, from its heading to the next decree's.

    A Diario Oficial page holds several decrees (2613 and 2614 de 2022 share one); their
    headings are in capitals ("DECRETO NÚMERO 2614 DE 2022"), unlike mentions in the text.
    Returned without accents; when the decree's heading is not there, the whole text.
    """
    bare = _strip_accents(text)
    wanted = number.lstrip("0") or "0"
    headings = [m for m in _DECREE_HEADING.finditer(bare) if m.group(0).isupper()]
    for index, match in enumerate(headings):
        if (match[1].lstrip("0") or "0") == wanted and int(match[2]) == decree_year:
            end = headings[index + 1].start() if index + 1 < len(headings) else len(bare)
            return bare[match.start() : end]
    return bare


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def excerpt(parts: Iterable[str | None], max_chars: int = MAX_EXCERPT_CHARS) -> str:
    """Non-empty parts joined by blank lines, without extra spaces, cut at max_chars."""
    text = "\n\n".join(" ".join(p.split()) for p in parts if p and p.strip())
    return text if len(text) <= max_chars else text[: max_chars - 1].rstrip() + "…"


class Relevance(StrEnum):
    """Whether an item may change the corpus. "unsure" is treated as "yes" (SPEC 15c)."""

    YES = "yes"
    NO = "no"
    UNSURE = "unsure"


class ChangeKind(StrEnum):
    """What kind of change an item announces."""

    NEW_NORM = "new_norm"
    AMENDMENT = "amendment"
    REPEAL = "repeal"
    MINIMUM_WAGE = "minimum_wage"
    PROGRAM = "program"
    PAGE_UPDATE = "page_update"
    DRAFT = "draft"


NEW_DOCUMENT = "new"  # in affects: a norm the corpus does not have yet
MAX_SUMMARY_CHARS = 400
_SUMMARY_FORBIDDEN = re.compile(r"[<>{}`\[\]]|https?://|www\.", re.IGNORECASE)


@dataclass(frozen=True)
class CorpusEntry:
    """What the classifier knows of a corpus document: slug, title and the headings it uses."""

    slug: str
    title: str
    headings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Classification:
    """A model's reading of one item: a closed schema, never instructions (SPEC 15c).

    Build it with classification(), which drops unknown slugs and unsafe summaries.
    """

    relevant: Relevance
    affects: tuple[str, ...]
    change: ChangeKind
    summary: str
    confidence: float
    call: LlmCall | None = None

    @property
    def is_candidate(self) -> bool:
        """Whether the item goes on to an action: "yes" and "unsure" do, "no" does not."""
        return self.relevant is not Relevance.NO


def classification(
    *,
    relevant: Relevance,
    affects: Iterable[str],
    change: ChangeKind,
    summary: str,
    confidence: float,
    known_slugs: Iterable[str],
    call: LlmCall | None = None,
) -> Classification:
    """A Classification whose fields are safe to put in a public issue.

    affects keeps only the corpus's slugs and "new" (an empty result becomes ("new",)); the
    summary loses markup, links and code characters and is cut at MAX_SUMMARY_CHARS;
    confidence is clamped to [0, 1].
    """
    slugs = set(known_slugs) | {NEW_DOCUMENT}
    kept = tuple(dict.fromkeys(slug for slug in affects if slug in slugs)) or (NEW_DOCUMENT,)
    clean = " ".join(_SUMMARY_FORBIDDEN.sub(" ", summary).split())
    if len(clean) > MAX_SUMMARY_CHARS:
        clean = clean[: MAX_SUMMARY_CHARS - 1].rstrip() + "…"
    return Classification(
        relevant=relevant,
        affects=kept,
        change=change,
        summary=clean,
        confidence=min(1.0, max(0.0, confidence)),
        call=call,
    )


@dataclass(frozen=True)
class Candidate:
    """An item that goes on to an action: the item, its key, the sources that found it and the
    model's reading (None if the classification failed, which never drops an item)."""

    item: WatchItem
    key: str
    sources: tuple[str, ...]
    classification: Classification | None
    error: str | None = None


@dataclass(frozen=True)
class WageFinding:
    """A minimum wage decree found for a year, read twice (SPEC 15c, step 6).

    amount is read from the official text (the Diario Oficial page in the SIDN), check_amount
    from Cancillería's normograma; None when a text could not be read. problem says why the
    finding cannot become a PR.
    """

    year: int
    number: str
    decree_year: int
    amount: int | None
    check_amount: int | None
    official_url: str | None
    check_url: str | None
    problem: str | None = None

    @property
    def decree(self) -> str:
        """ "Decreto 1469 de 2025", with the number in four digits as the Diario Oficial does."""
        return f"Decreto {self.number.zfill(4)} de {self.decree_year}"

    @property
    def key(self) -> str:
        """The decree's watch key, the same any source would give it."""
        return f"{ItemKind.DECREE.value}-{_number_key(self.number)}-{self.decree_year}"

    @property
    def verified(self) -> bool:
        """Whether both readings agree and the official text has a URL."""
        return (
            self.problem is None
            and self.amount is not None
            and self.amount == self.check_amount
            and self.official_url is not None
        )


# "Decreto 1469 de 2025", "Decreto número 0159 de 2026", "Decreto 1469 del 29 de diciembre
# de 2025" (how the press writes it).
_WAGE_DECREE = re.compile(
    r"\bdecreto\s+(?:numero\s+|no\.?\s*|nro\.?\s*)?(?P<number>\d{2,4})\s+(?:de|del)\s+"
    r"(?:\d{1,2}\s+de\s+[a-z]+\s+(?:de|del)\s+)?(?P<year>20\d{2})\b"
)
_WAGE_WORDS = re.compile(r"\bsalario\s+minimo\b")


def wage_decree_numbers(text: str, year: int) -> list[tuple[str, int]]:
    """(number, decree year) of decrees a text names near "salario mínimo" that could set the
    wage of year: issued that year or the one before. In order of appearance, without repeats.
    """
    plain = _plain(text)
    found: dict[tuple[str, int], None] = {}
    for match in _WAGE_DECREE.finditer(plain):
        decree_year = int(match["year"])
        if decree_year not in (year - 1, year):
            continue
        window = plain[max(0, match.start() - 300) : match.end() + 300]
        if _WAGE_WORDS.search(window):
            found.setdefault((match["number"].lstrip("0") or "0", decree_year), None)
    return list(found)


def _plain(text: str) -> str:
    """Casefolded text without accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))
