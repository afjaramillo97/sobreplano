"""The words of a news email (SPEC 17b)."""

from datetime import date

from sobreplano.application.alert_email import alert_links
from sobreplano.application.news_email import CapBlock, news_email
from sobreplano.domain.alerts import NewsTopic
from sobreplano.domain.digest import FoundProject
from sobreplano.domain.news import News

NEWS = News(
    name="2027-01-08-wage",
    topic=NewsTopic.WAGE,
    title="El tope VIS de 2027",
    source="Decreto 1 & 2",
    source_url="https://www.example.gov.co/d.pdf?a=1&b=2",
    body=(
        "Sube **10 %**\neste año.\n\n"
        "- Uno, en [Normas](https://viviendasobreplano.com/normas/)\n- Dos"
    ),
    wage_year=2027,
)
DAY = date(2027, 1, 7)
BLOCK = CapBlock(
    year=2027,
    cap_cop=289_161_900,
    under=(FoundProject("tropico", "Trópico <1>", 166_800_000, DAY),),
    over=(FoundProject("velvet", "Velvet", 605_000_000, DAY),),
)


def plain(text: str) -> str:
    return text.replace("\u00a0", " ")


def test_the_text_its_source_and_the_way_out() -> None:
    email = news_email(NEWS, None, alert_links("abc"), "ana@example.com")
    assert email.subject == "El tope VIS de 2027" and email.to == "ana@example.com"
    assert "Sube 10 % este año." in email.text
    assert "- Uno, en Normas (https://viviendasobreplano.com/normas/)\n- Dos" in email.text
    assert "Fuente oficial: Decreto 1 & 2, https://www.example.gov.co/d.pdf?a=1&b=2" in email.text
    assert "<strong>10 %</strong>" in email.html and "<ul" in email.html
    assert 'href="https://viviendasobreplano.com/normas/"' in email.html
    assert "d.pdf?a=1&amp;b=2" in email.html
    assert "/alertas/baja/#abc" in email.text and "List-Unsubscribe" in email.headers
    assert "tope VIS de 2027:" not in email.text
    assert "<img" not in email.html


def test_the_followed_projects_by_the_new_cap() -> None:
    email = news_email(NEWS, BLOCK, None)
    text = plain(email.text)
    assert "Lo que sigues y el tope VIS de 2027: $ 289.161.900" in text
    under, over = text.index("Quedan bajo el tope:"), text.index("Quedan por encima:")
    assert under < text.index("Trópico") < over < text.index("- Velvet, desde $ 605.000.000")
    assert "lo confirma su constructora" in text
    assert "Trópico &lt;1&gt;" in email.html
    assert email.headers == {} and "No quiero más avisos" not in text


def test_who_follows_nothing_with_a_price_gets_no_empty_block() -> None:
    empty = CapBlock(2027, 289_161_900, (), ())
    assert "Lo que sigues" not in news_email(NEWS, empty, None).text
