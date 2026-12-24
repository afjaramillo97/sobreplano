"""A piece of news about subsidies or the minimum wage, written and reviewed by a person (SPEC 17b).

The text is a file of news/, never something a model wrote or the corpus watch found by itself.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sobreplano.domain.alerts import NewsTopic
from sobreplano.domain.errors import DomainValidationError

MAX_TITLE_LENGTH = 120  # a subject that a phone still shows
_NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-(" + "|".join(NewsTopic) + ")")
_FRONT = re.compile(r"---\n(.*?)\n---\n(.*)", re.DOTALL)
_FIELDS = frozenset({"title", "source", "source_url", "wage_year"})
LINK = re.compile(r"\[([^\]\[]+)\]\((https://[^\s()\"\'<>]+)\)")


@dataclass(frozen=True)
class News:
    """One news email: its subject, its text in a little Markdown, and its official source."""

    name: str  # the file's name, which is also what keeps it from being sent twice
    topic: NewsTopic
    title: str
    source: str
    source_url: str
    body: str
    wage_year: int | None = None  # of the minimum wage it is about


def parse_news(name: str, text: str) -> News:
    """The news of a file called name (without its .es.md).

    Raises:
        DomainValidationError: if the name is not a date and a topic, a field is missing or
            unknown, the source is not https, or the text still has a gap in brackets or HTML.
    """
    named = _NAME.fullmatch(name)
    if named is None:
        raise DomainValidationError(f"a news is called date-topic, got {name!r}")
    _valid_day(named[1])
    topic = NewsTopic(named[2])
    parts = _FRONT.fullmatch(text.replace("\r\n", "\n"))
    if parts is None:
        raise DomainValidationError("the news has no front matter")
    fields = _fields(parts[1].splitlines())
    body = parts[2].strip()
    title = fields.get("title", "")
    if not 1 <= len(title) <= MAX_TITLE_LENGTH or not title.isprintable():
        raise DomainValidationError(f"title must have 1 to {MAX_TITLE_LENGTH} characters")
    source, source_url = fields.get("source", ""), fields.get("source_url", "")
    if not source or not re.fullmatch(r"https://\S+", source_url):
        raise DomainValidationError("a news needs its official source, with an https source_url")
    if not body:
        raise DomainValidationError("the news has no text")
    # A bracket that is not a link is a gap somebody forgot to fill, and HTML would be escaped.
    if re.search(r"[\[\]<>]", LINK.sub("", f"{title} {source} {body}")):
        raise DomainValidationError("the news still has a gap in brackets, a bad link or HTML")
    return News(name, topic, title, source, source_url, body, _wage_year(topic, fields))


def _valid_day(day: str) -> None:
    try:
        date.fromisoformat(day)
    except ValueError as error:
        raise DomainValidationError(f"{day} is not a day") from error


def _fields(lines: Iterable[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in lines:
        key, colon, value = line.partition(":")
        if not colon or key not in _FIELDS or key in fields:
            raise DomainValidationError(f"unknown, repeated or broken field: {line!r}")
        fields[key] = value.strip().strip('"')
    return fields


def _wage_year(topic: NewsTopic, fields: dict[str, str]) -> int | None:
    year = fields.get("wage_year")
    if (topic is NewsTopic.WAGE) != (year is not None):
        raise DomainValidationError("wage_year goes in the news about the wage, and only there")
    if year is None:
        return None
    if not re.fullmatch(r"20\d{2}", year):
        raise DomainValidationError(f"wage_year must be a year, got {year!r}")
    return int(year)
