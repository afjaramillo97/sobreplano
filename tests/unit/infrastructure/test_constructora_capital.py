"""Unit tests for the Constructora Capital parser, on hand-written HTML (never scraped HTML)."""

import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from sobreplano.domain.catalog import GeoPoint, HousingClass, Municipality, SaleStatus
from sobreplano.domain.errors import PageParseError
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.domain.scraping import FetchedPage, ParsedProjectPage
from sobreplano.infrastructure.scraping import constructora_capital
from sobreplano.infrastructure.scraping.constructora_capital import (
    CAPITAL_ZONES,
    ConstructoraCapitalSite,
)

SITE = ConstructoraCapitalSite()
BASE = "https://www.constructoracapital.com"
AXIS = f"{BASE}/proyecto/1/medellin-y-alrededores/envigado/262/axis"
PLACE = (
    "https://www.google.com.co/maps/place/6.171977710068938+-75.59416941716492"
    "/@6.171977710068938,-75.59416941716492,17z"
)
WAZE_PLACE = (
    "https://www.waze.com/es/live-map/directions/co/antioquia/envigado/axis?to=place.ChIJ1Y"
)


def card(zone: str, project_id: int, slug: str) -> str:
    href = f"proyecto/1/medellin-y-alrededores/{zone}/{project_id}/{slug}"
    return f"""
    <li class="inventario_si"><a href="{href}">
      <div class="info"><p class="tipo">APARTAMENTOS</p>
      <h2 class="subrayado"><strong>{zone}</strong></h2><p class="precio">Desde $1</p></div>
    </a></li>"""


def listing(*cards: str) -> str:
    return f'<div class="content"><ul class="grid colx3 grid_proyectos">{"".join(cards)}</ul></div>'


def project_page(canonical: str | None = AXIS, map_link: str | None = PLACE) -> FetchedPage:
    head = f'<link rel="canonical" href="{canonical}"/>' if canonical else ""
    location = f'<li><a href="{map_link}">Llega con GoogleMaps</a></li>' if map_link else ""
    html = f"""<html><head>{head}</head><body>
      <div id="header"><a>74 Proyectos</a><a>Proyectos (41)</a></div>
      <div class="contactos_barra"><a href="{WAZE_PLACE}">Llega con Waze</a>{location}</div>
      <div id="p_landing"><p class="tipo">APARTAMENTOS</p><p>Desde $710,200,000</p>
        <p class="enDolares">(139,820 US)*</p></div>
      <div id="p_plantas">
        <p class="destacado torre">Planta Apartamento 60.01 m2 Área Total</p>
        <p class="precio">$ 710,200,000</p><p class="enDolares">(139,820 US)</p>
        <p class="destacado">ÁREA TOTAL: 60.01 m2</p><p>ÁREA PRIVADA: 54.06 m2</p>
      </div>
      <div id="p_avances_tit"><div>AXIS / AVANCES DE OBRA</div></div>
      <div id="p_avances"><p>ULTIMA PUBLICACIÓN</p><h4>Octubre 2026</h4></div>
      <div id="p_otrosproyectos_tit"><div>TAMBIÉN PUEDEN INTERESARTE / OTROS PROYECTOS</div></div>
      <div id="p_otrosproyectos"><ul><li><p>Sabaneta</p><p>Desde $558,700,000</p></li></ul></div>
      <div id="footer"><p>Oficina Medellín Calle 19 # 43G-85</p></div>
      <div id="postfooter"><p>Apartamentos en Rionegro</p></div>
    </body></html>"""
    return FetchedPage(
        url=AXIS, status=200, html=html, fetched_at=datetime(2026, 11, 2, tzinfo=UTC)
    )


def test_project_urls_keeps_cards_in_the_zone_table_as_absolute_urls() -> None:
    html = listing(
        card("envigado", 262, "axis"),
        card("camino-verde", 216, "verde-olivo"),
        card("envigado", 262, "axis"),  # listed twice
    )
    assert SITE.project_urls(html) == [
        AXIS,
        f"{BASE}/proyecto/1/medellin-y-alrededores/camino-verde/216/verde-olivo",
    ]


@pytest.mark.parametrize(
    ("zone", "slug"),
    [
        ("rionegro-los-colegios", "monte-rosa"),  # outside the Aburrá Valley
        ("santa-fe", "urbanity-office"),  # offices
        ("santa-fe", "urbanity-renta-selecta"),  # rental only
        ("tierra-firme", "turquesa"),  # sold out, discarded by name
    ],
)
def test_project_urls_skips_out_of_scope_cards(zone: str, slug: str) -> None:
    assert SITE.project_urls(listing(card(zone, 1, slug))) == []


def test_unknown_zone_is_skipped_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        assert SITE.project_urls(listing(card("barrio-nuevo", 300, "nuevo"))) == []
    assert "unknown Capital zone 'barrio-nuevo'" in caplog.text


def test_parse_project_reads_slug_municipality_and_location() -> None:
    parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert parsed.canonical_url == AXIS
    assert parsed.slug == "capital-axis"
    assert parsed.municipality is Municipality.ENVIGADO
    assert parsed.location == GeoPoint(lat=6.171977710068938, lon=-75.59416941716492)


def test_clean_text_keeps_the_floor_plans_and_drops_chrome_progress_and_other_projects() -> None:
    parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert "Planta Apartamento 60.01 m2 Área Total\n$ 710,200,000" in parsed.text
    assert "ÁREA PRIVADA: 54.06 m2" in parsed.text
    for noise in ("74 Proyectos", "Octubre 2026", "OTROS PROYECTOS", "558,700,000", "43G-85"):
        assert noise not in parsed.text


def test_clean_text_drops_the_dollar_reference_but_keeps_ask_for_prices() -> None:
    # The dollar figure follows the daily exchange rate: kept, it changed every page's hash.
    page = project_page()
    page = FetchedPage(
        url=page.url,
        status=page.status,
        html=page.html.replace(
            '</div>\n      <div id="p_avances_tit">',
            '<p class="enDolares">Consultar precios y disponibilidad con Sala de Ventas</p>'
            '</div>\n      <div id="p_avances_tit">',
        ),
        fetched_at=page.fetched_at,
    )
    parsed = SITE.parse_project(page)
    assert parsed is not None
    assert "US)" not in parsed.text
    assert "Desde $710,200,000\n" in parsed.text
    assert "Consultar precios y disponibilidad con Sala de Ventas" in parsed.text


def test_clean_text_ignores_a_new_exchange_rate() -> None:
    today = project_page()
    tomorrow = FetchedPage(
        url=today.url,
        status=today.status,
        html=today.html.replace("139,820 US", "137,544 US"),
        fetched_at=today.fetched_at,
    )
    parsed_today, parsed_tomorrow = SITE.parse_project(today), SITE.parse_project(tomorrow)
    assert parsed_today is not None and parsed_tomorrow is not None
    assert parsed_today.text == parsed_tomorrow.text


def test_page_without_coordinates_has_no_location() -> None:
    # Capital's Waze link names a place, not a point; with no Google link there is none.
    parsed = SITE.parse_project(project_page(map_link=None))
    assert parsed is not None
    assert parsed.location is None


@pytest.mark.parametrize(
    "canonical",
    [
        f"{BASE}/proyecto/1/medellin-y-alrededores/rionegro-los-colegios/242/monte-rosa",
        f"{BASE}/proyecto/1/medellin-y-alrededores/santa-fe/219/urbanity-office",
        f"{BASE}/proyecto/2/bogota-y-sabana/usaquen/100/otro",
        "https://example.com/proyecto/1/medellin-y-alrededores/envigado/262/axis",
    ],
)
def test_parse_project_returns_none_out_of_scope(canonical: str) -> None:
    assert SITE.parse_project(project_page(canonical=canonical)) is None


def test_missing_canonical_is_a_parse_error() -> None:
    with pytest.raises(PageParseError, match="canonical"):
        SITE.parse_project(project_page(canonical=None))


def test_coordinates_outside_the_valley_are_a_parse_error() -> None:
    swapped = "https://www.google.com.co/maps/place/-75.5941694+6.1719777/@x"
    with pytest.raises(PageParseError, match="swapped"):
        SITE.parse_project(project_page(map_link=swapped))


def test_zone_table_only_maps_to_aburra_valley_municipalities() -> None:
    assert set(CAPITAL_ZONES.values()) <= set(Municipality)
    assert not any(zone.startswith("rionegro") for zone in CAPITAL_ZONES)


# Media (SPEC 14)


def no_media(soup: BeautifulSoup, canonical_url: str) -> tuple[ProjectMedia, ...]:
    return ()


MEDIA_FIXTURE = Path(__file__).parent / "fixtures" / "constructora_capital" / "media.html"
DATAS = f"{BASE}/web_datas"


def media_page() -> FetchedPage:
    return FetchedPage(
        url=f"{BASE}/proyecto/1/medellin-y-alrededores/envigado/900/prueba-media",
        status=200,
        html=MEDIA_FIXTURE.read_text(encoding="utf-8"),
        fetched_at=datetime(2026, 12, 8, 11, 0, tzinfo=UTC),
    )


def parsed_media() -> tuple[ProjectMedia, ...]:
    parsed = SITE.parse_project(media_page())
    assert parsed is not None
    return parsed.media


def test_gallery_images_come_with_their_mini_and_the_site_widths() -> None:
    images = [m for m in parsed_media() if m.kind is MediaKind.IMAGE]
    # The og:image is the cover even outside the gallery, at its original size (SPEC 14, step 13).
    assert [(m.url, m.position, m.thumb_url, m.width, m.thumb_width) for m in images] == [
        (f"{DATAS}/1700000000_fachada.webp", 0, None, 1000, None),
        (
            f"{DATAS}/1700000001_salon.jpg.webp",
            1,
            f"{DATAS}/1700000002_mini_salon.jpg.webp",
            1000,
            350,
        ),
        (f"{DATAS}/1700000003_piscina.webp", 2, f"{DATAS}/1700000003_mini_piscina.webp", 1000, 350),
    ]


def test_each_block_gives_its_plan_and_tour_with_its_areas() -> None:
    media = parsed_media()
    plans = [
        (m.url, m.thumb_url, m.unit_areas, m.width) for m in media if m.kind is MediaKind.FLOOR_PLAN
    ]
    assert plans == [
        (
            f"{DATAS}/1700000010_60.webp",
            f"{DATAS}/1700000010_mini_60.webp",
            (Decimal("60.01"), Decimal("54.06")),
            None,
        ),
        (
            f"{DATAS}/1700000011_54a.webp",
            f"{DATAS}/1700000011_mini_54a.webp",
            (Decimal("54.19"), Decimal("48.20")),
            None,
        ),
        (
            f"{DATAS}/1700000012_54b.webp",
            f"{DATAS}/1700000012_mini_54b.webp",
            (Decimal("54.19"), Decimal("48.75")),
            None,
        ),
    ]
    tours = [(m.url, m.unit_areas) for m in media if m.kind is MediaKind.TOUR]
    # The block's Matterport, listed again in #p_recorridos_360, stays on the block only.
    assert tours == [
        (f"{BASE}/panoramas360/prueba-media/", None),
        ("https://my.matterport.com/show/?m=iqH19cR3bgj", (Decimal("60.01"), Decimal("54.06"))),
    ]


def test_videos_include_the_construction_progress_one_removed_from_the_text() -> None:
    videos = [m.url for m in parsed_media() if m.kind is MediaKind.VIDEO]
    assert videos == [
        "https://www.youtube.com/watch?v=J1X3F0aH4yI",
        "https://www.youtube.com/watch?v=t-SrGb6tHg0",
    ]


def test_progress_photos_and_bad_links_are_not_media(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        media = parsed_media()
    assert not any("avance" in m.url for m in media)
    assert "media URL dropped" in caplog.text and "javascript:alert(1)" in caplog.text


def test_reading_media_leaves_the_clean_text_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    with_media = SITE.parse_project(media_page())
    monkeypatch.setattr(constructora_capital, "_media", no_media)
    without_media = SITE.parse_project(media_page())
    assert with_media is not None and without_media is not None
    assert with_media.text == without_media.text
    assert "ÁREA TOTAL: 60.01" in with_media.text and "Octubre 2026" not in with_media.text


# Catalog status (SPEC 16)


def landing_page(
    price: str = "Desde $619,800,000", label: str = "", kind: str = "APARTAMENTOS"
) -> ParsedProjectPage:
    html = f"""<html><head><title>Velvet</title><link rel="canonical" href="{AXIS}"/></head>
    <body><div id="header"><a>Vivienda VIS</a></div>
      <div id="p_landing"><div class="resumen"><div class="info"><p>{label}</p><h2>{kind}</h2>
        <p class="precio">{price}</p></div>
        <a href="https://api.whatsapp.com/send?phone=576041112233">WhatsApp</a></div></div>
      <div id="p_otrosproyectos"><p class="precio">Desde $1,000</p></div>
      <p>*Los precios de vivienda VIS están en salarios mínimos.</p></body></html>"""
    page = FetchedPage(
        url=AXIS, status=200, html=html, fetched_at=datetime(2026, 12, 21, tzinfo=UTC)
    )
    parsed = SITE.parse_project(page)
    assert parsed is not None
    return parsed


@pytest.mark.parametrize(
    ("price", "status", "from_price"),
    [
        ("Desde $619,800,000", SaleStatus.SELLING, 619_800_000),
        ("Desde $0", SaleStatus.SELLING, None),
        ("Éxito en Ventas. Totalmente vendido.", SaleStatus.SOLD_OUT, None),
        ("Consultar precios", SaleStatus.SELLING, None),
    ],
)
def test_the_header_gives_the_status_and_the_projects_own_price(
    price: str, status: SaleStatus, from_price: int | None
) -> None:
    parsed = landing_page(price)
    assert (parsed.sale_status, parsed.from_price_cop) == (status, from_price)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("", HousingClass.UNKNOWN),  # the menu and the footnote name VIS on every page
        ("VIS", HousingClass.VIS),
        ("Aplica Subsidio VIS", HousingClass.VIS),
        ("VIS y VIP", HousingClass.VIS_VIP),
        ("No VIS", HousingClass.NO_VIS),
        ("Zona VIP", HousingClass.UNKNOWN),
    ],
)
def test_vis_comes_from_the_header_label(label: str, expected: HousingClass) -> None:
    assert landing_page(label=label).housing_class is expected


def test_the_header_names_the_use_and_the_sales_whatsapp() -> None:
    assert landing_page(kind="OFICINAS").sale_status is SaleStatus.NOT_HOUSING
    assert landing_page().whatsapp_number == "576041112233"


def test_a_page_with_no_price_label_is_unknown(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING"):
        parsed = SITE.parse_project(project_page())
    assert parsed is not None
    assert parsed.sale_status is SaleStatus.UNKNOWN
    assert "no price label" in caplog.text
