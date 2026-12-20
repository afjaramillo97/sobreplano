"""Redaction of personal data (email, phone, ID number) and of sensitive mentions in text."""

import re
import unicodedata
from dataclasses import dataclass

EMAIL = "email"
PHONE = "phone"
ID_NUMBER = "id_number"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Colombian mobile: 10 digits starting with 3, optional +57 and separators. The lookarounds keep
# it from matching inside a longer number such as a price written with dots.
_PHONE = re.compile(r"(?<![\d.,])(?:\+?57[\s.-]?)?3\d{2}[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)(?![.,]\d)")
# A number only counts as an ID when a keyword comes up to three words before it: a bare
# 1.234.567.890 can just as well be a price.
_KEYWORD = r"(?:c[eé]dula|c\.c\.|cc|documento|nit|pasaporte|id)"
_ID_NUMBER = re.compile(
    rf"(?<![^\W\d_]){_KEYWORD}(?![^\W\d_])(?:[\s:.,#-]+[^\W\d_]+){{0,3}}[\s:.,#-]*"
    r"(?P<number>\d(?:\.?\d){5,9})(?!\d)(?![.,]\d)",
    re.IGNORECASE,
)

_REPLACEMENTS = {EMAIL: "[correo]", PHONE: "[teléfono]", ID_NUMBER: "[documento]"}


@dataclass(frozen=True)
class Redaction:
    """The text with personal data replaced, and the kind of each replacement."""

    text: str
    kinds: list[str]  # "email", "phone", "id_number" or "sensitive", in order of appearance


def redact_personal_data(text: str) -> Redaction:
    """Replace emails, Colombian mobile numbers and keyword-tagged ID numbers in text.

    An ID number is redacted only after a keyword (cédula, CC, documento, NIT, pasaporte, ID),
    so prices such as $450.000.000 or 3.000.000 are never touched. It never raises.
    """
    # (start, end, kind); phone before id_number so the same span is read as a phone.
    spans: list[tuple[int, int, str]] = [
        *((m.start(), m.end(), EMAIL) for m in _EMAIL.finditer(text)),
        *((m.start(), m.end(), PHONE) for m in _PHONE.finditer(text)),
        *((m.start("number"), m.end("number"), ID_NUMBER) for m in _ID_NUMBER.finditer(text)),
    ]
    spans.sort(key=lambda span: span[0])
    pieces: list[str] = []
    kinds: list[str] = []
    cursor = 0
    for start, end, kind in spans:
        if start < cursor:  # overlaps a span already replaced
            continue
        pieces.append(text[cursor:start])
        pieces.append(_REPLACEMENTS[kind])
        kinds.append(kind)
        cursor = end
    pieces.append(text[cursor:])
    return Redaction("".join(pieces), kinds)


SENSITIVE = "sensitive"
SENSITIVE_PLACEHOLDER = "[dato sensible]"

# A sentence, or a question opened mid-text by "¿": "Soy víctima, ¿qué me dan?" keeps the
# question. A decimal point may split a sentence; that only makes a match less likely.
_SENTENCE = re.compile(r"¿?[^.!?¿\n]+[.!?]*")
_WORD = re.compile(r"[^\W\d_]+")

# First-person markers: the person speaks about themselves or their household.
_FIRST_PERSON = frozenset(
    {
        "yo",
        "soy",
        "somos",
        "fui",
        "fuimos",
        "estoy",
        "estamos",
        "tengo",
        "tenemos",
        "padezco",
        "padecemos",
        "sufro",
        "sufrimos",
        "pertenezco",
        "pertenecemos",
        "vivo",
        "vivimos",
        "convivo",
        "cuido",
        "cuidamos",
    }
)
_PRONOUN_BEFORE_VERB = frozenset({"me", "nos"})  # "me diagnosticaron", "nos reconocieron"
_REPORTING_VERBS = frozenset({"diagnosticaron", "reconocieron", "declararon", "detectaron"})
_POSSESSIVES = frozenset({"mi", "mis", "nuestro", "nuestra", "nuestros", "nuestras"})
_FAMILY = frozenset(
    {
        "hijo",
        "hija",
        "hijos",
        "hijas",
        "esposo",
        "esposa",
        "pareja",
        "novio",
        "novia",
        "mama",
        "papa",
        "mamas",
        "papas",
        "madre",
        "padre",
        "padres",
        "hermano",
        "hermana",
        "hermanos",
        "hermanas",
        "abuelo",
        "abuela",
        "abuelos",
        "nieto",
        "nieta",
        "suegro",
        "suegra",
        "tio",
        "tia",
        "bebe",
        "familia",
        "hogar",
    }
)
# Ley 1581, art. 5, and victim status. Exact words, so that "trans" never matches "transporte"
# and "enferma" never matches "enfermera".
_SENSITIVE_WORDS = frozenset(
    {
        "victima",
        "victimas",
        "desplazamiento",
        "cancer",
        "vih",
        "sida",
        "diabetes",
        "diabetico",
        "diabetica",
        "autismo",
        "autista",
        "depresion",
        "epilepsia",
        "alzheimer",
        "parkinson",
        "dialisis",
        "enfermo",
        "enferma",
        "enfermos",
        "enfermedad",
        "enfermedades",
        "ciego",
        "ciega",
        "sordo",
        "sorda",
        "invalidez",
        "indigena",
        "indigenas",
        "raizal",
        "raizales",
        "gitano",
        "gitana",
        "catolico",
        "catolica",
        "cristiano",
        "cristiana",
        "judio",
        "judia",
        "musulman",
        "musulmana",
        "ateo",
        "atea",
        "gay",
        "lesbiana",
        "trans",
        "lgbt",
        "lgbti",
        "lgbtiq",
        "sindicato",
        "militante",
    }
)
_SENSITIVE_PREFIXES = (
    "discapacid",
    "discapacit",
    "desplazad",
    "desmoviliz",
    "reinsert",
    "afrocolombian",
    "afrodescendient",
    "palenquer",
    "esquizofren",
    "paraplej",
    "cuadriplej",
    "tetraplej",
    "homosexual",
    "bisexual",
    "transgener",
    "sindicalist",
    "evangelic",
    "embarazad",
)
_SENSITIVE_PHRASES = (("silla", "de", "ruedas"), ("testigo", "de", "jehova"))
# A preposition of topic between the marker and the term means the person asks about a group,
# not about themselves: "tengo dudas sobre el subsidio para víctimas".
_TOPIC_WORDS = frozenset({"sobre", "para", "acerca", "respecto", "segun", "pregunta", "duda"})
_TOPIC_WORDS_PLURAL = frozenset({"dudas", "preguntas", "informacion"})
_MAX_DISTANCE = 5  # words from the marker to the term


def _plain_words(text: str) -> list[str]:
    decomposed = unicodedata.normalize("NFD", text.lower())
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _WORD.findall(stripped)


def _markers(words: list[str]) -> list[int]:
    positions: list[int] = []
    for index, word in enumerate(words):
        following = words[index + 1 : index + 3]
        if word in _FIRST_PERSON:
            positions.append(index)
        elif word in _PRONOUN_BEFORE_VERB and following[:1] and following[0] in _REPORTING_VERBS:
            positions.append(index + 1)
        elif word in _POSSESSIVES:
            # "mi hijo", "mi hija menor": the marker is the family word itself.
            positions.extend(index + 1 + k for k, other in enumerate(following) if other in _FAMILY)
    return positions


def _terms(words: list[str]) -> list[int]:
    positions = [
        index
        for index, word in enumerate(words)
        if word in _SENSITIVE_WORDS or word.startswith(_SENSITIVE_PREFIXES)
    ]
    for phrase in _SENSITIVE_PHRASES:
        size = len(phrase)
        positions.extend(
            index
            for index in range(len(words) - size + 1)
            if tuple(words[index : index + size]) == phrase
        )
    return positions


def _mentions_sensitive_data(sentence: str) -> bool:
    words = _plain_words(sentence)
    topic = _TOPIC_WORDS | _TOPIC_WORDS_PLURAL
    for marker in _markers(words):
        for term in _terms(words):
            if 0 < term - marker <= _MAX_DISTANCE and not topic.intersection(
                words[marker + 1 : term]
            ):
                return True
    return False


def redact_sensitive_mentions(text: str) -> Redaction:
    """Replace each sentence where the person tells sensitive data about themselves.

    A sentence is replaced by "[dato sensible]" when a first-person or family marker ("soy",
    "tengo", "padezco", "mi hijo", "me diagnosticaron"...) is followed, within five words and
    with no "sobre" or "para" between them, by a term of Ley 1581, art. 5 (health, disability,
    ethnic origin, beliefs, sexual orientation, union) or of victim status. Without a
    first-person marker nothing is touched ("apartamentos para personas con discapacidad").
    Every replacement adds "sensitive" to kinds. It never raises.
    """
    pieces: list[str] = []
    kinds: list[str] = []
    cursor = 0
    for match in _SENTENCE.finditer(text):
        sentence = match.group()
        if not _mentions_sensitive_data(sentence):
            continue
        # Keep the spaces around the sentence; only its words go.
        start = match.start() + len(sentence) - len(sentence.lstrip())
        end = match.start() + len(sentence.rstrip())
        pieces.append(text[cursor:start])
        pieces.append(SENSITIVE_PLACEHOLDER)
        kinds.append(SENSITIVE)
        cursor = end
    pieces.append(text[cursor:])
    return Redaction("".join(pieces), kinds)
