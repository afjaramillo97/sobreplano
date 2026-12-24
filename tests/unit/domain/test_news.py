"""What a piece of news must have before it may be sent (SPEC 17b)."""

from pathlib import Path

import pytest

from sobreplano.domain.alerts import NewsTopic
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.news import parse_news

NEWS = Path(__file__).resolve().parents[3] / "news"
WAGE = """---
title: "El tope VIS de 2027"
source: Decreto 1 de 2026
source_url: https://www.example.gov.co/d.pdf
wage_year: 2027
---

Sube **10 %**. Más en [Normas](https://viviendasobreplano.com/normas/).
"""


def test_a_news_says_its_topic_its_source_and_its_wage() -> None:
    news = parse_news("2027-01-08-wage", WAGE)
    assert (news.topic, news.title, news.wage_year) == (
        NewsTopic.WAGE,
        "El tope VIS de 2027",
        2027,
    )
    assert news.source_url == "https://www.example.gov.co/d.pdf"
    assert news.body.startswith("Sube")


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("2027-01-08-other", WAGE, "date-topic"),
        ("../2027-01-08-wage", WAGE, "date-topic"),
        ("2027-02-30-wage", WAGE, "not a day"),
        ("2027-01-08-wage", "Sin encabezado", "front matter"),
        ("2027-01-08-wage", WAGE.replace("wage_year: 2027\n", ""), "wage_year"),
        ("2027-01-08-subsidy", WAGE, "wage_year"),
        ("2027-01-08-wage", WAGE.replace("https://www", "http://www"), "https"),
        ("2027-01-08-wage", WAGE.replace("source: Decreto 1 de 2026\n", ""), "source"),
        ("2027-01-08-wage", WAGE.replace("title:", "titulo:"), "unknown"),
        ("2027-01-08-wage", WAGE.replace("10 %", "[porcentaje]"), "gap"),
        ("2027-01-08-wage", WAGE.replace("10 %", "<b>10</b>"), "HTML"),
        ("2027-01-08-wage", WAGE.replace("(https://vivienda", "(http://vivienda"), "bad link"),
        ("2027-01-08-wage", WAGE.split("\nSube")[0], "text"),
    ],
)
def test_a_news_that_is_not_ready_is_refused(name: str, text: str, reason: str) -> None:
    with pytest.raises(DomainValidationError, match=reason):
        parse_news(name, text)


def test_every_news_of_the_folder_may_be_sent() -> None:
    files = [path for path in NEWS.iterdir() if path.name != "README.md"]
    assert all(path.name.endswith(".es.md") for path in files)
    for path in files:
        parse_news(path.name.removesuffix(".es.md"), path.read_text(encoding="utf-8"))
