"""Unit tests for the Londoño Gómez parser, on hand-written HTML (never scraped HTML)."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from sobreplano.domain.catalog import GeoPoint, HousingClass, Municipality, SaleStatus
from sobreplano.domain.errors import PageParseError
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.domain.scraping import FetchedPage, ParsedProjectPage
from sobreplano.infrastructure.scraping import londono_gomez
from sobreplano.infrastructure.scraping.londono_gomez import (
    BASE_URL,
    SLUG_ALIASES,
    LondonoGomezSite,
    municipality_from_name,
)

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


def test_a_short_map_link_is_left_for_later() -> None:
    parsed = status_page('<a href="https://maps.app.goo.gl/jYGkWeYC">Ver en Google Maps</a>')
    assert (parsed.location, parsed.map_link) == (None, "https://maps.app.goo.gl/jYGkWeYC")


def test_swapped_coordinates_are_a_parse_error() -> None:
    swapped = "https://ul.waze.com/ul?ll=-75.5595961%2C6.3295825"
    with pytest.raises(PageParseError, match="swapped"):
        SITE.parse_project(project_page(map_link=swapped))


# Media (SPEC 14)


def no_media(soup: BeautifulSoup, canonical_url: str) -> tuple[ProjectMedia, ...]:
    return ()


UPLOADS = f"{BASE_URL}/wp-content/uploads"
THUMBS = f"{UPLOADS}/elementor/thumbs"
CROP = "rwvq5qyisuvyj5sa8bc0dkb3v24ykxyiz4cuolmv3k"


def media_page(robots: str = "index, follow, max-image-preview:large") -> FetchedPage:
    return FetchedPage(
        url=CANONICAL,
        status=200,
        html=fixture("media.html").replace("__ROBOTS__", robots),
        fetched_at=datetime(2026, 12, 8, 11, 0, tzinfo=UTC),
    )


def parsed_media(robots: str = "index, follow") -> tuple[ProjectMedia, ...]:
    parsed = SITE.parse_project(media_page(robots))
    assert parsed is not None
    return parsed.media


def test_the_og_image_in_the_gallery_is_the_cover_with_its_elementor_crop() -> None:
    images = [m for m in parsed_media() if m.kind is MediaKind.IMAGE]
    assert [(m.url, m.position, m.thumb_url, m.thumb_width) for m in images] == [
        (
            f"{UPLOADS}/2026/05/primavela-fachada.webp",
            0,
            f"{THUMBS}/primavela-fachada-{CROP}.webp",
            420,
        ),
        (
            f"{UPLOADS}/2026/05/primavela-salon.webp",
            1,
            f"{THUMBS}/primavela-salon-{CROP}.webp",
            420,
        ),
    ]
    # Header logos and the other projects' loop grid are not the project's images.
    assert not any("logo" in m.url or "otro-proyecto" in m.url for m in parsed_media())


def test_plans_take_the_srcset_size_closest_above_640_and_the_block_area() -> None:
    plans = [
        (m.url, m.thumb_url, m.thumb_width, m.unit_areas)
        for m in parsed_media()
        if m.kind is MediaKind.FLOOR_PLAN
    ]
    assert plans == [
        (
            f"{UPLOADS}/2026/05/primavela-tipo-b.webp",
            f"{UPLOADS}/2026/05/primavela-tipo-b-768x432.webp",
            768,
            (Decimal("55.58"), None),
        ),
        (
            f"{UPLOADS}/2026/05/primavela-tipo-c.webp",
            f"{UPLOADS}/2026/05/primavela-tipo-c-768x432.webp",
            768,
            (Decimal("73.05"), None),
        ),
        (
            f"{UPLOADS}/2026/05/primavela-tipo-c1.webp",
            f"{UPLOADS}/2026/05/primavela-tipo-c1-768x432.webp",
            768,
            (Decimal("73.05"), None),
        ),
    ]


def test_tours_are_the_360_iframes_and_videos_the_youtube_thumbnails() -> None:
    media = parsed_media()
    assert [m.url for m in media if m.kind is MediaKind.TOUR] == [
        "https://visualid-arq.com/public/360_PRIMAVELA/",
        "https://onelinkapps.com/LondonoGomez/Primavela",
    ]
    assert [m.url for m in media if m.kind is MediaKind.VIDEO] == [
        "https://www.youtube.com/watch?v=qrTLtIimMDs"
    ]


def test_noimageindex_keeps_only_tours_and_videos() -> None:
    kinds = {m.kind for m in parsed_media("index, follow, noimageindex")}
    assert kinds == {MediaKind.TOUR, MediaKind.VIDEO}


def test_reading_media_leaves_the_clean_text_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    with_media = SITE.parse_project(media_page())
    monkeypatch.setattr(londono_gomez, "_media", no_media)
    without_media = SITE.parse_project(media_page())
    assert with_media is not None and without_media is not None
    assert with_media.text == without_media.text


# Catalog status (SPEC 16)


def badge(label: str, project_type: str = "Apartamentos") -> str:
    return (
        '<div class="e-con-full"><h2 class="elementor-heading-title">'
        f'{project_type}</h2><span class="estado-badge">{label}</span></div>'
    )


def block(name: str, *, sold: bool = False) -> str:
    mark = '<h2 class="elementor-heading-title">Vendido</h2>' if sold else ""
    plan = f"{UPLOADS}/2026/05/{name.replace(' ', '-').lower()}.webp"
    return f"""<div class="e-con"><div class="e-con">
      <div class="elementor-widget-image"><a href="{plan}"><img src="{plan}"></a></div></div>
      <div class="e-con">{mark}<h2 class="elementor-heading-title">{name}</h2>
      <p>Área total:</p><p>60 m²</p></div></div>"""


# Another project's card, whose badge and link are not this project's.
OTHER_PROJECT = f'<div class="elementor-widget-loop-grid">{badge("Completamente vendido")}</div>'


def status_page(
    *body: str, title: str = "Apartamentos en Bello", description: str = ""
) -> ParsedProjectPage:
    html = (
        f'<html><head><title>{title}</title><link rel="canonical" href="{CANONICAL}"/>'
        f'<meta name="description" content="{description}"/></head>'
        f"<body>{''.join(body)}{OTHER_PROJECT}</body></html>"
    )
    page = FetchedPage(
        url=CANONICAL, status=200, html=html, fetched_at=datetime(2026, 12, 21, tzinfo=UTC)
    )
    parsed = SITE.parse_project(page)
    assert parsed is not None
    return parsed


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Lanzamiento", SaleStatus.LAUNCH),
        ("En venta", SaleStatus.SELLING),
        ("Construcción y venta", SaleStatus.SELLING),
        ("Completamente vendido", SaleStatus.SOLD_OUT),
        ("Preventa VIP", SaleStatus.UNKNOWN),
    ],
)
def test_sale_status_is_the_projects_own_badge(label: str, expected: SaleStatus) -> None:
    assert status_page(badge(label), block("Tipo A")).sale_status is expected


def test_every_block_sold_is_sold_out_whatever_the_badge_says() -> None:
    selling = badge("Construcción y venta")
    all_sold = status_page(selling, block("Tipo A", sold=True), block("Tipo B", sold=True))
    assert all_sold.sale_status is SaleStatus.SOLD_OUT
    one_left = status_page(selling, block("Tipo A", sold=True), block("Tipo B"))
    assert one_left.sale_status is SaleStatus.SELLING


def test_a_page_about_offices_is_not_housing() -> None:
    offices = status_page(title="Oficinas y consultorios en El Poblado")
    assert offices.sale_status is SaleStatus.NOT_HOUSING
    assert status_page(badge("En venta", "Consultorios")).sale_status is SaleStatus.NOT_HOUSING


def test_a_page_with_no_badge_is_unknown_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    # A redesign breaks both selectors on every page: it must not empty the catalog.
    with caplog.at_level("WARNING"):
        assert status_page().sale_status is SaleStatus.UNKNOWN
    assert "no sale badge" in caplog.text


def test_vis_comes_from_the_description_and_never_from_the_body() -> None:
    assert status_page("<p>Tope VIS 2026</p>").housing_class is HousingClass.UNKNOWN
    declared = status_page(description="Apartamentos VIS en Bello")
    assert declared.housing_class is HousingClass.VIS


def test_the_whatsapp_number_is_the_pages_sales_one() -> None:
    link = '<a href="https://api.whatsapp.com/send?phone=573001112233&text=Hola">Asesor</a>'
    assert status_page(link).whatsapp_number == "573001112233"
    assert status_page().whatsapp_number is None


def test_a_plan_carries_its_blocks_title_not_the_sold_mark() -> None:
    parsed = status_page(badge("En venta"), block("Tipo A1", sold=True))
    assert [m.unit_name for m in parsed.media if m.kind is MediaKind.FLOOR_PLAN] == ["Tipo A1"]


def test_the_sold_mark_follows_its_blocks_title_in_the_clean_text() -> None:
    text = status_page(badge("En venta"), block("Tipo A"), block("Tipo B", sold=True)).text
    lines = text.splitlines()
    assert lines.index("Vendido") == lines.index("Tipo B") + 1
