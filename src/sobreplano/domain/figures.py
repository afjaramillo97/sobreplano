"""Figures, SMMLV amounts, norm citations and links in an answer, and whether each has a source."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

MIN_AMOUNT_COP = Decimal(1_000_000)
TOLERANCE = Decimal("0.005")  # 0.5 % of the source value

# A number with optional thousands separators and decimals, then an optional unit. The unit
# "M" is case-sensitive so "58 m²" is never read as millions.
_FIGURE = re.compile(
    r"(?<![\w.,])(?P<number>\d+(?:[.,]\d+)*)"
    r"(?P<unit>\s*%"
    r"|\s*mil\s+millones\b"
    r"|\s*(?:millones|millón|millon|millions?)\b"
    r"|\s*(?:MM|M)(?![\w²])"
    r")?",
    re.IGNORECASE,
)
_CASE_SENSITIVE_UNITS = frozenset({"M", "MM"})
_MULTIPLIERS = {
    "mil millones": Decimal(1_000_000_000),
    "millones": Decimal(1_000_000),
    "millón": Decimal(1_000_000),
    "millon": Decimal(1_000_000),
    "million": Decimal(1_000_000),
    "millions": Decimal(1_000_000),
    "mm": Decimal(1_000_000),
    "m": Decimal(1_000_000),
}

Kind = Literal["amount", "percent"]


@dataclass(frozen=True)
class Figure:
    """A figure found in a text: its value and the text it was read from."""

    kind: Kind
    value: Decimal  # pesos for an amount, percentage points for a percent
    raw: str


def parse_number(token: str) -> Decimal:
    """Read a number written as 445.000.000, 445,000,000, 8,54, 8.54 or 1.234,5.

    Groups of exactly three digits after every separator are thousands; otherwise the last
    separator is the decimal point. "8.540" therefore reads as 8540, as in Spanish.
    """
    separators = [c for c in token if c in ".,"]
    if not separators:
        return Decimal(token)
    groups = re.split(r"[.,]", token)
    if len(set(separators)) == 1 and all(len(group) == 3 for group in groups[1:]):
        return Decimal("".join(groups))
    decimal_mark = separators[-1]
    whole, _, fraction = token.rpartition(decimal_mark)
    return Decimal(re.sub(r"[.,]", "", whole) + "." + fraction)


def find_figures(text: str) -> list[Figure]:
    """Every amount of at least 1.000.000 COP and every percentage in text, in order.

    Numbers below 1.000.000 without "%" are ignored: years, bedrooms, areas, months.
    """
    figures: list[Figure] = []
    for match in _FIGURE.finditer(text):
        value, unit = _read(match)
        if unit == "%":
            figures.append(Figure("percent", value, match.group(0).strip()))
        elif value >= MIN_AMOUNT_COP:
            figures.append(Figure("amount", value, match.group(0).strip()))
    return figures


def all_numbers(text: str) -> list[Decimal]:
    """Every number in text with its unit applied, whatever its size.

    Used on tool results and user messages, the sources an answer's figures must come from.
    """
    return [_read(match)[0] for match in _FIGURE.finditer(text)]


def near_any(value: Decimal, sources: Sequence[Decimal], tolerance: Decimal = TOLERANCE) -> bool:
    """True if value is within tolerance (a fraction of the source) of some source."""
    return any(abs(value - source) <= abs(source) * tolerance for source in sources)


def ungrounded_figures(
    reply: str, sources: Sequence[Decimal], tolerance: Decimal = TOLERANCE
) -> list[Figure]:
    """The figures of reply that are not, within tolerance, any of the source numbers.

    sources are the numbers of the tool results, user messages and tool arguments of the
    conversation (see all_numbers); an empty result means every figure has a source.
    """
    return [f for f in find_figures(reply) if not near_any(f.value, sources, tolerance)]


def _read(match: re.Match[str]) -> tuple[Decimal, str]:
    value = parse_number(match.group("number"))
    unit = re.sub(r"\s+", " ", (match.group("unit") or "").strip())
    if unit.upper() in _CASE_SENSITIVE_UNITS and unit != unit.upper():
        # "m" or "mm" in lowercase is a unit of length, not millions.
        return value, ""
    if unit == "%":
        return value, "%"
    multiplier = _MULTIPLIERS.get(unit.lower())
    return (value * multiplier, unit) if multiplier is not None else (value, "")


# --- SPEC 15a: amounts in minimum wages, citations of norms and links ---

# "150 SMMLV", "30 salarios mínimos", "135 SMLMV", "20 minimum wages"; "(150)" before the
# words, as norms write it, counts too.
_SMMLV = re.compile(
    r"(?<![\w.,])\(?(?P<number>\d+(?:[.,]\d+)?)\)?\s*"
    r"(?:SMMLV|SMLMV|SMMLMV|SMLV|salarios?\s+m[ií]nimos?|minimum\s+wages?)\b",
    re.IGNORECASE,
)
_CITATION = re.compile(
    r"\b(?P<kind>Ley|Law|Decreto(?:\s+Legislativo|\s+Ley)?|Decree|Circular(?:\s+Externa)?"
    r"|Resoluci[oó]n|Resolution)"
    r"\s+(?:No\.?\s*|n[uú]mero\s+|nro\.?\s*)?(?P<number>\d{1,5})"
    r"\s+(?:de|of|del)\s+(?:\d{1,2}\s+de\s+\w+\s+de\s+)?(?P<year>(?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_LINK = re.compile(r"https?://[^\s)\]>\"'<]+", re.IGNORECASE)
_KIND_NAMES = {
    "ley": "law",
    "law": "law",
    "decree": "decree",
    "circular": "circular",
    "resolucion": "resolution",
    "resolución": "resolution",
    "resolution": "resolution",
}


@dataclass(frozen=True)
class Citation:
    """A norm cited in a text, as type, number (without leading zeros) and year."""

    kind: str  # law, decree, circular or resolution
    number: int
    year: int
    raw: str


def find_smmlv_amounts(text: str) -> list[Figure]:
    """Every amount written in minimum wages (SMMLV) in text, in order."""
    return [
        Figure("amount", parse_number(match.group("number")), match.group(0).strip())
        for match in _SMMLV.finditer(text)
    ]


def ungrounded_smmlv(reply: str, sources: Sequence[Decimal]) -> list[Figure]:
    """SMMLV amounts of reply whose number is not exactly one of the source numbers."""
    return [f for f in find_smmlv_amounts(reply) if not near_any(f.value, sources, Decimal(0))]


def find_citations(text: str) -> list[Citation]:
    """Every citation of a law, decree, circular or resolution with number and year."""
    citations: list[Citation] = []
    for match in _CITATION.finditer(text):
        first = match.group("kind").split()[0].casefold()
        kind = "decree" if first.startswith("decret") else _KIND_NAMES.get(first, first)
        citations.append(
            Citation(kind, int(match.group("number")), int(match.group("year")), match.group(0))
        )
    return citations


def ungrounded_citations(reply: str, sources: Sequence[str]) -> list[Citation]:
    """Citations of reply that match no citation of the source texts in type, number and year."""
    known = {(c.kind, c.number, c.year) for text in sources for c in find_citations(text)}
    return [c for c in find_citations(reply) if (c.kind, c.number, c.year) not in known]


def find_links(text: str) -> list[str]:
    """Every http(s) URL in text, without trailing punctuation."""
    return [_clean_link(match.group(0)) for match in _LINK.finditer(text)]


def ungrounded_links(reply: str, sources: Sequence[str]) -> list[str]:
    """URLs of reply that appear in none of the source texts (trailing slash ignored)."""
    known = {link.rstrip("/") for text in sources for link in find_links(text)}
    return [link for link in find_links(reply) if link.rstrip("/") not in known]


def _clean_link(link: str) -> str:
    return link.rstrip(".,;:!?*_")
