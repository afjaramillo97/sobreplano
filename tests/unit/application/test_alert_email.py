"""The words of the alerts, pinned: what a person reads about each change (SPEC 17b)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from sobreplano.application.alert_email import (
    CONFIRM,
    alert_email,
    alert_links,
    change_line,
    held_email,
    subject_line,
)
from sobreplano.domain.changes import Change, ChangeKind, HoldReason
from sobreplano.domain.digest import Digest, FoundProject, ProjectNews, SearchNews

DAY = date(2026, 12, 24)
K = ChangeKind
PRICE = Change(
    project_id=uuid4(),
    slug="velvet",
    project="Velvet",
    developer_slug="constructora-capital",
    day=DAY,
    kind=K.PRICE_DOWN,
    unit_id=uuid4(),
    unit="Planta Apartamento 62.00 m2 Área Total",
    area_m2=Decimal("62.00"),
    old_price_cop=310_000_000,
    new_price_cop=298_000_000,
)
LINKS = alert_links("abc")
FOUND = FoundProject("tropico", "Trópico", 166_800_000, DAY)


def about(kind: ChangeKind) -> Change:
    return replace(PRICE, kind=kind)


def plain(text: str) -> str:
    return text.replace("\u00a0", " ").replace("\u2212", "-")


def digest(*changes: Change, searches: tuple[SearchNews, ...] = ()) -> Digest:
    projects = (ProjectNews("velvet", "Velvet", changes),) if changes else ()
    return Digest(projects, searches)


@pytest.mark.parametrize(
    ("change", "line", "subject"),
    [
        (
            PRICE,
            "Apartamento 62 m²: bajó de $ 310.000.000 a $ 298.000.000 (-3,9 %)",
            "Velvet bajó a $ 298.000.000",
        ),
        (
            replace(PRICE, kind=K.PRICE_UP, unit_id=None, area_m2=None, new_price_cop=325_500_000),
            "El precio «desde» subió de $ 310.000.000 a $ 325.500.000 (+5,0 %)",
            "Velvet subió a $ 325.500.000",
        ),
        (
            replace(about(K.FIRST_PRICE), new_price_cop=280_000_000),
            "Ya tiene precio: desde $ 280.000.000",
            "Velvet ya tiene precio: desde $ 280.000.000",
        ),
        (
            replace(about(K.NEW_UNIT), area_m2=Decimal("71.35")),
            "Nueva tipología: 71,35 m², $ 298.000.000",
            "Velvet tiene una tipología nueva",
        ),
        (
            about(K.UNIT_SOLD),
            "Se vendió la tipología de 62 m²",
            "Se vendió una tipología de Velvet",
        ),
        (about(K.ON_SALE), "Pasó de lanzamiento a venta", "Velvet pasó de lanzamiento a venta"),
        (
            about(K.SOLD_OUT),
            "La constructora lo da por vendido",
            "La constructora da por vendido Velvet",
        ),
        (
            about(K.WITHDRAWN),
            "Ya no aparece en el sitio de la constructora",
            "Velvet ya no aparece en el sitio de la constructora",
        ),
        (about(K.BACK), "Volvió al catálogo", "Velvet volvió al catálogo"),
    ],
)
def test_each_change_in_words(change: Change, line: str, subject: str) -> None:
    assert plain(change_line(change)) == line
    assert plain(subject_line(digest(change))) == subject


BACK = replace(
    PRICE,
    kind=K.PRICE_UP,
    old_price_cop=407_900_000,
    new_price_cop=435_700_000,
    had_it_on=date(2026, 12, 10),
)


def test_a_price_that_comes_back_says_when_it_had_it() -> None:
    assert plain(change_line(BACK)) == (
        "Apartamento 62 m²: volvió a $ 435.700.000, el precio que tenía el 10 dic"
        " (estaba en $ 407.900.000, +6,8 %)"
    )
    assert plain(subject_line(digest(BACK))) == "Velvet volvió a $ 435.700.000"
    own = replace(BACK, unit_id=None, unit=None, area_m2=None)
    assert plain(change_line(own)).startswith("El precio «desde» volvió a $ 435.700.000,")
    in_january = replace(BACK, day=date(2027, 1, 4))
    assert "el precio que tenía el 10 dic 2026 (" in plain(change_line(in_january))


def test_the_subject_counts_when_there_is_more_than_one_fact() -> None:
    one, two = SearchNews("VIS", (FOUND,)), SearchNews("Bello", (FOUND, FOUND))
    assert subject_line(digest(PRICE, about(K.ON_SALE))) == "2 cambios en tus proyectos"
    assert subject_line(digest(searches=(one,))) == "Trópico cumple tu búsqueda «VIS»"
    assert subject_line(digest(searches=(two,))) == "2 proyectos nuevos en tus búsquedas"
    assert (
        subject_line(digest(PRICE, searches=(one,)))
        == "1 cambio en tus proyectos y 1 proyecto nuevo en tus búsquedas"
    )


def test_the_email_has_the_facts_the_link_and_the_fixed_line() -> None:
    email = alert_email(digest(PRICE, searches=(SearchNews("VIS", (FOUND,)),)), LINKS)
    text = plain(email.text)
    for part in (
        "Velvet\n- Apartamento 62 m²: bajó de $ 310.000.000 a $ 298.000.000 (-3,9 %) · 24 dic 2026",
        "https://viviendasobreplano.com/proyectos/velvet/\n",
        "Empezaron a cumplir «VIS»\n- Trópico, desde $ 166.800.000 · 24 dic 2026",
        CONFIRM,
        f"No quiero más avisos: {LINKS.unsubscribe}",
        "Elegir qué me llega: https://viviendasobreplano.com/cuenta/#avisos",
    ):
        assert part in text
    assert CONFIRM in email.html and LINKS.unsubscribe in email.html
    # No image and no pixel: nothing tells whether it was opened.
    assert "<img" not in email.html and "src=" not in email.html


def test_two_unit_types_of_one_area_are_told_apart() -> None:
    other = replace(PRICE, unit_id=uuid4(), unit="Tipo B")
    text = alert_email(digest(PRICE, other), LINKS).text
    assert "(Planta Apartamento 62.00 m2 Área Total)" in text and "(Tipo B)" in text


def test_names_are_escaped_and_never_break_the_subject() -> None:
    name = 'Velvet <script>alert("x")</script>\nBcc: nadie@example.com'
    change = replace(PRICE, project=name)
    search = SearchNews("<b>VIS</b>", (replace(FOUND, project=name),))
    email = alert_email(Digest((ProjectNews("velvet", name, (change,)),), (search,)), LINKS)
    assert "<script>" not in email.html and "<b>" not in email.html
    assert "\n" not in subject_line(Digest((ProjectNews("velvet", name, (change,)),)))


def test_a_launch_found_without_a_price() -> None:
    project = replace(FOUND, from_price_cop=None, seen_on=None)
    text = alert_email(digest(searches=(SearchNews("Lanzamientos", (project,)),)), LINKS).text
    assert "Trópico, sin precio publicado" in text


def test_the_owner_gets_the_held_changes_with_their_commands() -> None:
    held = replace(PRICE, held=HoldReason.BIG_MOVE)
    email = held_email([held, replace(held, unit="Tipo B")], DAY)
    assert email.subject == "Avisos, 2026-12-24: 2 cambios retenidos"
    assert "un precio se movió más de 25 %" in email.text
    command = "release_changes --developer constructora-capital --day 2026-12-24"
    assert f"{command} --release" in email.text and f"{command} --discard" in email.text


def test_the_links_carry_a_token_and_never_the_address() -> None:
    email = alert_email(digest(PRICE), LINKS, "ana@example.com")
    assert email.to == "ana@example.com"
    assert email.headers == {
        "List-Unsubscribe": "<https://viviendasobreplano.com/api/alerts/unsubscribe?token=abc>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    assert "ana@example.com" not in email.text + email.html
    assert alert_email(digest(PRICE), None).headers == {}
