"""Unit tests for reading media URL candidates from a page, on hand-written HTML."""

from dataclasses import replace
from decimal import Decimal

import pytest
from bs4 import BeautifulSoup

from sobreplano.domain.media import ImageVariant, MediaCandidate, MediaKind
from sobreplano.infrastructure.scraping.media_links import (
    MediaSelectors,
    block_areas,
    css_blocks,
    images_indexable,
    media_candidates,
)

BASE = "https://example.com/"
SELECTORS = MediaSelectors(
    gallery=".gallery a[href]",
    unit_blocks=css_blocks(".block"),
    unit_plan="a.plan[href]",
    unit_tour="a.tour[href]",
    project_tours=".tours a[href], .tours iframe[src]",
    videos="iframe.video[src], img.video[src]",
)


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def of_kind(candidates: list[MediaCandidate], kind: MediaKind) -> list[MediaCandidate]:
    return [c for c in candidates if c.kind is kind]


def test_reading_media_does_not_change_the_page() -> None:
    page = soup(
        '<meta property="og:image" content="/og.webp">'
        '<div class="gallery"><a href="a.webp" style="background:url(a-mini.webp)"></a></div>'
        '<div class="block"><a class="plan" href="p.webp"><img src="p-300x200.webp"></a>'
        "<p>Área total: 50 m²</p></div>"
    )
    before = str(page)
    media_candidates(page, BASE, SELECTORS)
    assert str(page) == before


def test_relative_urls_are_made_absolute_against_the_base() -> None:
    page = soup(
        '<meta property="og:image" content="web_datas/og.webp">'
        '<div class="gallery"><a href="web_datas/a.webp"></a></div>'
    )
    images = of_kind(
        media_candidates(page, "https://www.constructoracapital.com/", SELECTORS), MediaKind.IMAGE
    )
    assert [(c.url, c.is_og_image) for c in images] == [
        ("https://www.constructoracapital.com/web_datas/og.webp", True),
        ("https://www.constructoracapital.com/web_datas/a.webp", False),
    ]


def test_the_og_image_width_is_read_when_the_page_states_it() -> None:
    page = soup(
        '<meta property="og:image" content="https://example.com/og.webp">'
        '<meta property="og:image:width" content="2560">'
    )
    (og,) = media_candidates(page, BASE, SELECTORS)
    assert og.width == 2560


def test_variants_come_from_the_background_image_the_srcset_and_the_src() -> None:
    page = soup(
        '<div class="gallery">'
        '<a href="a.webp" style="background-image:url(\'a_mini.webp\');"></a>'
        '<a href="b.webp"><img src="b-1024x576.webp"'
        ' srcset="b-1024x576.webp 1024w, b-300x169.webp 300w"></a>'
        '<a href="c.webp"><img src="thumbs/c-hash.webp"></a>'
        "</div>"
    )
    a, b, c = media_candidates(page, BASE, SELECTORS)
    assert a.variants == (ImageVariant(f"{BASE}a_mini.webp", None),)
    assert b.variants == (
        ImageVariant(f"{BASE}b-1024x576.webp", 1024),
        ImageVariant(f"{BASE}b-300x169.webp", 300),
    )
    assert c.variants == (ImageVariant(f"{BASE}thumbs/c-hash.webp", None),)


def test_a_srcset_without_descriptors_takes_the_width_from_the_name() -> None:
    page = soup(
        '<div class="gallery"><a href="b.webp">'
        '<img srcset="b-768x432.webp, b-2x.webp 2x"></a></div>'
    )
    (b,) = media_candidates(page, BASE, SELECTORS)
    assert b.variants == (
        ImageVariant(f"{BASE}b-768x432.webp", 768),
        ImageVariant(f"{BASE}b-2x.webp", None),
    )


def test_wordpress_sizes_elsewhere_on_the_page_are_the_last_resort() -> None:
    selectors = replace(SELECTORS, wordpress_sizes=True)
    page = soup(
        '<div class="hero" style="background-image:url(https://example.com/up/a-1024x683.webp)"></div>'
        '<div class="gallery"><a href="https://example.com/up/a.webp"></a>'
        '<a href="https://example.com/up/b.webp"><img src="https://example.com/thumbs/b-x.webp"></a></div>'
        '<img src="https://example.com/up/b-768x512.webp">'
    )
    a, b = media_candidates(page, BASE, selectors)
    assert a.variants == (ImageVariant("https://example.com/up/a-1024x683.webp", 1024),)
    # b publishes its own small image, so the page is not searched for sizes.
    assert b.variants == (ImageVariant("https://example.com/thumbs/b-x.webp", None),)


def test_a_block_gives_its_plan_and_tour_with_its_areas() -> None:
    page = soup(
        '<div class="block"><a class="plan" href="p.webp"><img src="p_mini.webp"></a>'
        "<p>ÁREA TOTAL: 60.01 m2</p><p>ÁREA PRIVADA: 54.06 m2</p>"
        '<a class="tour" href="https://my.matterport.com/show/?m=iqH19cR3bgj">360</a></div>'
        '<div class="block"><a class="plan" href="q.webp"></a><p>Sin áreas</p></div>'
    )
    plan, tour = media_candidates(page, BASE, SELECTORS)
    areas = (Decimal("60.01"), Decimal("54.06"))
    assert (plan.kind, plan.url, plan.unit_areas) == (MediaKind.FLOOR_PLAN, f"{BASE}p.webp", areas)
    assert plan.variants == (ImageVariant(f"{BASE}p_mini.webp", None),)
    assert (tour.kind, tour.unit_areas) == (MediaKind.TOUR, areas)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ÁREA TOTAL: 67.36 m2 ÁREA PRIVADA: 61.61 m2", ("67.36", "61.61")),
        (
            "Planta Apartamento 67.36 m2 Área Total Desde $ 558,700,000 ÁREA TOTAL: 67.36 m2",
            ("67.36", None),
        ),
        ("ÁREA PRIVADA: 64.32", (None, "64.32")),
        ("Área total: 51,70 m²", ("51.70", None)),
        ("Área total: 194 Características", ("194", None)),
        ("Área total: 43,6 Interior m²", ("43.6", None)),
        ("Área total: 52 m² Área privada de 46m²", ("52", "46")),
    ],
)
def test_block_areas_read_both_sites_formats(
    text: str, expected: tuple[str | None, str | None]
) -> None:
    total, private = expected
    assert block_areas(text) == (
        None if total is None else Decimal(total),
        None if private is None else Decimal(private),
    )


def test_a_block_without_areas_has_none() -> None:
    assert block_areas("Planta típica torre 1") is None


def test_tours_and_videos_are_read_from_links_iframes_and_images() -> None:
    page = soup(
        '<div class="tours"><a href="https://visualid-arq.com/x/">360</a>'
        '<iframe src="https://onelinkapps.com/LondonoGomez/X"></iframe></div>'
        '<iframe class="video" src="https://www.youtube.com/embed/J1X3F0aH4yI"></iframe>'
        '<img class="video" src="https://img.youtube.com/vi/qrTLtIimMDs/maxresdefault.jpg">'
    )
    candidates = media_candidates(page, BASE, SELECTORS)
    assert [c.url for c in of_kind(candidates, MediaKind.TOUR)] == [
        "https://visualid-arq.com/x/",
        "https://onelinkapps.com/LondonoGomez/X",
    ]
    assert len(of_kind(candidates, MediaKind.VIDEO)) == 2


@pytest.mark.parametrize(
    ("content", "indexable"),
    [
        ("index, follow, max-image-preview:large", True),
        ("index, follow, noimageindex", False),
        ("NONE", False),
        ("noindex", True),
    ],
)
def test_images_indexable_reads_the_robots_meta(content: str, indexable: bool) -> None:
    assert images_indexable(soup(f'<meta name="robots" content="{content}">')) is indexable


def test_a_page_without_robots_meta_is_indexable() -> None:
    assert images_indexable(soup("<p>sin meta</p>"))
