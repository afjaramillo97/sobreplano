"""Unit tests for the Londoño Gómez parser, on hand-written HTML (never scraped HTML)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from sobreplano.domain.catalog import GeoPoint, Municipality
from sobreplano.domain.errors import PageParseError
from sobreplano.domain.scraping import FetchedPage
from sobreplano.infrastructure.scraping.londono_gomez import (
    SLUG_ALIASES,
    LondonoGomezSite,
    municipality_from_name,
)
from sobreplano.infrastructure.scraping.manual_locations import MANUAL_LOCATIONS

FIXTURES = Path(__file__).parent / "fixtures" / "londono_gomez"
EZZENTI = GeoPoint(lat=6.2731, lon=-75.5871)
PRIMAVELA = GeoPoint(lat=6.3295825, lon=-75.5595961)
SITE = LondonoGomezSite()
WAZE_LINK = (
    "https://ul.waze.com/ul?place=ChIJ5Q9kF1MvRI4RiH&amp;ll=6.32958250%2C-75.55959610"
    "&amp;navigate=yes"
)
CANONICAL = "https://londonogomez.com/proyecto-vivienda/antioquia/bello/primavela/"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def project_page(
    canonical: str | None = CANONICAL, map_link: str | None = WAZE_LINK
) -> FetchedPage:
    head = f'<link rel="canonical" href="{canonical}" />' if canonical else ""
    location = f'<a href="{map_link}">¿Como llegar con Waze?</a>' if map_link else ""
    html = (
        fixture("project.html").replace("__CANONICAL__", head).replace("__PROJECT_MAP__", location)
    )
    return FetchedPage(
        url=CANONICAL,
        status=200,
        html=html,
        fetched_at=datetime(2026, 11, 30, 15, 0, tzinfo=UTC),
    )


def test_listing_url_is_the_final_one_with_no_redirect() -> None:
    assert SITE.listing_url == "https://londonogomez.com/proyectos-vivienda/"


def test_project_urls_keeps_valley_projects_once_in_page_order() -> None:
    assert SITE.project_urls(fixture("listing-page-1.html")) == [
        "https://londonogomez.com/proyecto-vivienda/antioquia/bello/primavela/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/medellin/avenida-central/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/la-estrella/costa-azul/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/envigado/vivaltta/",
    ]


@pytest.mark.parametrize(
    "href",
    [
        "https://londonogomez.com/proyecto-vivienda/antioquia/rionegro/sky-tower/",
        "https://londonogomez.com/proyecto-vivienda/atlantico/barranquilla/mint/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/bello/atlantica-outlet/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/medellin/prueba/",
        "https://londonogomez.com/proyecto-mixto/6728",
        "https://example.com/proyecto-vivienda/antioquia/bello/primavela/",
        "https://londonogomez.com/proyectos-vivienda/antioquia/bello/primavela",
    ],
)
def test_project_urls_skips_out_of_scope_links(href: str) -> None:
    assert SITE.project_urls(f'<a href="{href}">x</a>') == []


def test_project_urls_makes_relative_links_absolute() -> None:
    html = '<a href="/proyecto-vivienda/antioquia/bello/primavela/">Primavela</a>'
    assert SITE.project_urls(html) == [CANONICAL]


def test_next_listing_url_follows_the_next_link() -> None:
    assert (
        SITE.next_listing_url(fixture("listing-page-1.html"))
        == "https://londonogomez.com/proyectos-vivienda/?e-page-50e6480=2"
    )


def test_next_listing_url_is_none_on_the_last_page() -> None:
    assert SITE.next_listing_url(fixture("listing-page-last.html")) is None


def test_next_listing_url_ignores_another_host() -> None:
    html = '<a class="page-numbers next" href="https://example.com/?e-page-50e6480=2">Siguiente</a>'
    assert SITE.next_listing_url(html) is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Medellín", Municipality.MEDELLIN),
        ("La Estrella", Municipality.LA_ESTRELLA),
        ("la-estrella", Municipality.LA_ESTRELLA),
        ("Itagüí", Municipality.ITAGUI),
        (" SABANETA ", Municipality.SABANETA),
        ("Rionegro", None),
        ("", None),
    ],
)
def test_municipality_from_name(name: str, expected: Municipality | None) -> None:
    assert municipality_from_name(name) == expected


def test_parse_project_reads_canonical_slug_and_municipality() -> None:
    parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert parsed.canonical_url == CANONICAL
    assert parsed.municipality is Municipality.BELLO
    assert parsed.slug == "primavela"


def test_location_is_the_projects_waze_link_not_an_office_map() -> None:
    # The header and footer link offices on Google Maps; the project only has Waze.
    parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert parsed.location == PRIMAVELA


def test_clean_text_keeps_prices_and_unit_types() -> None:
    parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert "Desde: $500.000.000" in parsed.text
    assert "Apartamento tipo B\nÁrea total:\n55.58 m ²\nDesde:\n$500.000.000" in parsed.text


@pytest.mark.parametrize(
    "noise",
    [
        "USD",  # follows the exchange rate
        "EURO",
        "Ezzenti",  # another project's card, with its price
        "$400.000.000",
        "Comprar apartamento",  # blog posts
        "Inicio",  # header
        "Política de privacidad",  # footer
        "Nombre completo",  # form
        "tracking",  # script
        "color",  # style
    ],
)
def test_clean_text_drops_noise(noise: str) -> None:
    parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert noise not in parsed.text


@pytest.mark.parametrize(("new", "stored"), sorted(SLUG_ALIASES.items()))
def test_a_renamed_slug_comes_back_as_the_stored_one(new: str, stored: str) -> None:
    canonical = f"https://londonogomez.com/proyecto-vivienda/antioquia/medellin/{new}/"
    parsed = SITE.parse_project(project_page(canonical=canonical))
    assert parsed is not None
    assert parsed.slug == stored
    assert parsed.canonical_url == canonical


def test_the_drupal_canonical_still_parses() -> None:
    # Pages stored before 2026-11-26 are re-parsed by `evals extraction build`.
    drupal = "https://londonogomez.com/proyectos-vivienda/antioquia/bello/primavela"
    parsed = SITE.parse_project(project_page(canonical=drupal))
    assert parsed is not None
    assert (parsed.slug, parsed.municipality) == ("primavela", Municipality.BELLO)


@pytest.mark.parametrize(
    "canonical",
    [
        "https://londonogomez.com/proyecto-vivienda/antioquia/bello/atlantica-outlet/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/medellin/prueba/",
        "https://londonogomez.com/proyecto-vivienda/antioquia/rionegro/canto/",
        "https://londonogomez.com/proyecto-vivienda/atlantico/barranquilla/mint/",
        "https://londonogomez.com/proyecto-mixto/6728",
        "https://example.com/proyecto-vivienda/antioquia/bello/primavela/",
    ],
)
def test_parse_project_returns_none_out_of_scope(canonical: str) -> None:
    assert SITE.parse_project(project_page(canonical=canonical)) is None


def test_out_of_scope_page_needs_no_map_link() -> None:
    page = project_page(
        canonical="https://londonogomez.com/proyecto-vivienda/antioquia/rionegro/canto/",
        map_link=None,
    )
    assert SITE.parse_project(page) is None


def test_missing_canonical_is_a_parse_error() -> None:
    with pytest.raises(PageParseError, match="canonical"):
        SITE.parse_project(project_page(canonical=None))


def test_no_project_map_gives_no_location_even_with_office_maps() -> None:
    parsed = SITE.parse_project(project_page(map_link=None))
    assert parsed is not None
    assert parsed.location is None


def test_manual_location_is_the_last_resort(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(MANUAL_LOCATIONS, "ezzenti", EZZENTI)
    canonical = "https://londonogomez.com/proyecto-vivienda/antioquia/medellin/ezzenti/"
    parsed = SITE.parse_project(project_page(canonical=canonical, map_link=None))
    assert parsed is not None
    assert parsed.location == EZZENTI


def test_a_map_link_wins_over_the_manual_location(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(MANUAL_LOCATIONS, "ezzenti", EZZENTI)
    canonical = "https://londonogomez.com/proyecto-vivienda/antioquia/medellin/ezzenti/"
    parsed = SITE.parse_project(project_page(canonical=canonical))
    assert parsed is not None
    assert parsed.location == PRIMAVELA


def test_swapped_coordinates_are_a_parse_error() -> None:
    swapped = "https://ul.waze.com/ul?ll=-75.5595961%2C6.3295825"
    with pytest.raises(PageParseError, match="swapped"):
        SITE.parse_project(project_page(map_link=swapped))
