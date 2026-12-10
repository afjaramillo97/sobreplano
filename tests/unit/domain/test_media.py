"""Unit tests for the media URL rules, variant choice, cover choice and unit type matching."""

import re
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from sobreplano.domain.catalog import UnitType
from sobreplano.domain.media import (
    MAX_FLOOR_PLANS,
    MAX_IMAGES,
    MAX_MEDIA_URL_LENGTH,
    MAX_TOURS,
    MAX_VIDEOS,
    ImageVariant,
    MediaCandidate,
    MediaKind,
    MediaPolicy,
    ProjectMedia,
    allowed_media,
    media_from_candidates,
    unit_type_for_areas,
    youtube_id,
)

HOST = "www.constructoracapital.com"
BASE = f"https://{HOST}/web_datas"
POLICY = MediaPolicy(
    image_hosts=frozenset({HOST}),
    tour_hosts=frozenset({"my.matterport.com", "visualid-arq.com", HOST}),
)
MATTERPORT = "https://my.matterport.com/show/?m=iqH19cR3bgj"


def image(
    url: str,
    *variants: ImageVariant,
    width: int | None = None,
    og: bool = False,
) -> MediaCandidate:
    return MediaCandidate(
        kind=MediaKind.IMAGE, url=url, width=width, variants=variants, is_og_image=og
    )


def mini(name: str, width: int | None = None) -> ImageVariant:
    return ImageVariant(f"{BASE}/1_mini_{name}", width)


def urls(media: tuple[ProjectMedia, ...], kind: MediaKind) -> list[str]:
    return [m.url for m in media if m.kind is kind]


def only(media: tuple[ProjectMedia, ...]) -> ProjectMedia:
    assert len(media) == 1
    return media[0]


def collect(candidates: list[MediaCandidate], policy: MediaPolicy = POLICY) -> list[str]:
    rejected: list[str] = []
    media_from_candidates(candidates, policy, on_reject=lambda url, _reason: rejected.append(url))
    return rejected


# URL rules


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        f"http://{HOST}/web_datas/a.webp",
        "https://evil.example/web_datas/a.webp",
        f"https://{HOST}:8443/web_datas/a.webp",
        f"https://user:pass@{HOST}/web_datas/a.webp",
        f"https://user@{HOST}/web_datas/a.webp",
        f"{BASE}/a.webp#x",
        f"{BASE}/a b.webp",
        f'{BASE}/a".webp',
        f"{BASE}/a'.webp",
        f"{BASE}/a<b>.webp",
        f"{BASE}/a.gif",
        f"{BASE}/a.svg",
        f"{BASE}/a.webp.html",
        f"{BASE}/{'a' * MAX_MEDIA_URL_LENGTH}.webp",
    ],
)
def test_unsafe_or_foreign_image_urls_are_dropped_and_reported(url: str) -> None:
    rejected: list[str] = []
    media = media_from_candidates(
        [image(url)], POLICY, on_reject=lambda bad, _reason: rejected.append(bad)
    )
    assert media == ()
    assert rejected == [url]


@pytest.mark.parametrize("name", ["a.jpg", "a.JPEG", "a.png", "a.webp", "a.avif", "a-cw2.jpg.webp"])
def test_image_extensions_are_case_insensitive_and_the_last_one_counts(name: str) -> None:
    url = f"{BASE}/{name}"
    assert urls(media_from_candidates([image(url)], POLICY), MediaKind.IMAGE) == [url]


def test_an_image_url_of_exactly_the_maximum_length_is_kept() -> None:
    url = f"{BASE}/{'a' * (MAX_MEDIA_URL_LENGTH - len(BASE) - len('/.webp'))}.webp"
    assert len(url) == MAX_MEDIA_URL_LENGTH
    assert urls(media_from_candidates([image(url)], POLICY), MediaKind.IMAGE) == [url]


def test_matterport_is_normalized_to_its_model_id() -> None:
    candidate = MediaCandidate(
        kind=MediaKind.TOUR, url="https://my.matterport.com/show?m=iqH19cR3bgj&play=1"
    )
    assert only(media_from_candidates([candidate], POLICY)).url == MATTERPORT


@pytest.mark.parametrize(
    "url",
    [
        "https://my.matterport.com/show/?m=short",
        "https://my.matterport.com/show/?m=iqH19cR3bgj!",
        "https://my.matterport.com/show/",
        "https://my.matterport.com/models/iqH19cR3bgj",
        "https://tours.example/show/?m=iqH19cR3bgj",
        "http://visualid-arq.com/tropico360/tropico.html",
    ],
)
def test_bad_tours_are_dropped(url: str) -> None:
    candidate = MediaCandidate(kind=MediaKind.TOUR, url=url)
    assert collect([candidate]) == [url]


def test_other_tour_hosts_lose_their_query_string() -> None:
    candidate = MediaCandidate(
        kind=MediaKind.TOUR, url="https://visualid-arq.com/tropico360/tropico.html?utm=x"
    )
    tour = only(media_from_candidates([candidate], POLICY))
    assert tour.url == "https://visualid-arq.com/tropico360/tropico.html"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/embed/J1X3F0aH4yI?rel=0",
        "https://youtube.com/watch?v=J1X3F0aH4yI&t=10",
        "https://youtu.be/J1X3F0aH4yI",
        "https://img.youtube.com/vi/J1X3F0aH4yI/maxresdefault.jpg",
    ],
)
def test_the_four_youtube_formats_become_a_watch_url(url: str) -> None:
    candidate = MediaCandidate(kind=MediaKind.VIDEO, url=url)
    video = only(media_from_candidates([candidate], POLICY))
    assert video.url == "https://www.youtube.com/watch?v=J1X3F0aH4yI"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/embed/short",
        "https://www.youtube.com/watch?v=J1X3F0aH4yI&v=t-SrGb6tHg0",
        "https://www.youtube.com/user/J1X3F0aH4yI",
        "https://youtube.evil.example/embed/J1X3F0aH4yI",
        "http://youtu.be/J1X3F0aH4yI",
        "https://img.youtube.com/vi/J1X3F0aH4yI",
    ],
)
def test_other_video_urls_are_not_youtube_ids(url: str) -> None:
    assert youtube_id(url) is None


def test_repeated_urls_are_kept_once_in_page_order() -> None:
    media = media_from_candidates(
        [
            image(f"{BASE}/a.webp", mini("a.webp")),
            image(f"{BASE}/b.webp", mini("b.webp")),
            image(f"{BASE}/a.webp", mini("a.webp")),
            MediaCandidate(kind=MediaKind.VIDEO, url="https://youtu.be/J1X3F0aH4yI"),
            MediaCandidate(kind=MediaKind.VIDEO, url="https://www.youtube.com/embed/J1X3F0aH4yI"),
            MediaCandidate(kind=MediaKind.TOUR, url=MATTERPORT),
            MediaCandidate(kind=MediaKind.TOUR, url=f"{MATTERPORT}&play=1"),
        ],
        POLICY,
    )
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/a.webp", f"{BASE}/b.webp"]
    assert len(urls(media, MediaKind.VIDEO)) == 1
    assert urls(media, MediaKind.TOUR) == [MATTERPORT]


def test_each_kind_is_capped_and_numbered_from_zero() -> None:
    letters = "abcdefghijklmnopqrst"
    media = media_from_candidates(
        [
            *(image(f"{BASE}/{c}.webp", mini(f"{c}.webp")) for c in letters),
            *(
                MediaCandidate(kind=MediaKind.TOUR, url=f"https://visualid-arq.com/{c}.html")
                for c in letters
            ),
            *(
                MediaCandidate(kind=MediaKind.VIDEO, url=f"https://youtu.be/{c * 11}")
                for c in letters
            ),
            *(
                MediaCandidate(
                    kind=MediaKind.FLOOR_PLAN,
                    url=f"{BASE}/plan-{c}.webp",
                    unit_areas=(Decimal(50 + i), None),
                )
                for i, c in enumerate(letters)
            ),
        ],
        POLICY,
    )
    for kind, cap in (
        (MediaKind.IMAGE, MAX_IMAGES),
        (MediaKind.TOUR, MAX_TOURS),
        (MediaKind.VIDEO, MAX_VIDEOS),
        (MediaKind.FLOOR_PLAN, MAX_FLOOR_PLANS),
    ):
        assert [m.position for m in media if m.kind is kind] == list(range(cap))


def test_noimageindex_keeps_tours_and_videos_only() -> None:
    media = media_from_candidates(
        [
            image(f"{BASE}/a.webp", mini("a.webp")),
            MediaCandidate(
                kind=MediaKind.FLOOR_PLAN, url=f"{BASE}/plan.webp", unit_areas=(Decimal(60), None)
            ),
            MediaCandidate(kind=MediaKind.TOUR, url=MATTERPORT),
            MediaCandidate(kind=MediaKind.VIDEO, url="https://youtu.be/J1X3F0aH4yI"),
        ],
        POLICY,
        index_images=False,
    )
    assert {m.kind for m in media} == {MediaKind.TOUR, MediaKind.VIDEO}


# Cover


def test_the_og_image_is_the_cover_when_the_gallery_has_it_with_a_variant() -> None:
    media = media_from_candidates(
        [
            image(f"{BASE}/og.webp", og=True),
            image(f"{BASE}/a.webp", mini("a.webp")),
            image(f"{BASE}/og.webp", mini("og.webp")),
        ],
        POLICY,
    )
    cover = media[0]
    assert (cover.url, cover.position, cover.thumb_url) == (
        f"{BASE}/og.webp",
        0,
        f"{BASE}/1_mini_og.webp",
    )
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/og.webp", f"{BASE}/a.webp"]


CAPITAL = MediaPolicy(
    image_hosts=frozenset({HOST}),
    tour_hosts=frozenset(),
    cover_from_og=True,
    upload_prefix=re.compile(r"^\d+_"),
)


def test_an_og_image_outside_the_gallery_is_dropped_for_the_first_image_with_a_variant() -> None:
    # Londoño Gómez: Mazzi's main image is not in the gallery and has no small variant.
    media = media_from_candidates(
        [
            image(f"{BASE}/og.webp", og=True),
            image(f"{BASE}/no-mini.webp"),
            image(f"{BASE}/a.webp", mini("a.webp")),
        ],
        POLICY,
    )
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/a.webp", f"{BASE}/no-mini.webp"]


def test_with_cover_from_og_an_og_image_outside_the_gallery_is_the_cover_anyway() -> None:
    # Capital, Villa Vento on 2026-12-09: the main image is not in the gallery (SPEC 14, step 13).
    media = media_from_candidates(
        [
            image(f"{BASE}/og.webp", og=True),
            image(f"{BASE}/no-mini.webp"),
            image(f"{BASE}/a.webp", mini("a.webp")),
        ],
        CAPITAL,
    )
    assert urls(media, MediaKind.IMAGE) == [
        f"{BASE}/og.webp",
        f"{BASE}/no-mini.webp",
        f"{BASE}/a.webp",
    ]
    assert media[0].thumb_url is None


def test_the_og_image_takes_the_variant_of_its_copy_uploaded_again_to_the_gallery() -> None:
    # Capital, San Agustín on 2026-12-09: og 1657757599_e7.webp, gallery 1657757910_e7.webp.
    media = media_from_candidates(
        [
            image(f"{BASE}/1657757599_e7.webp", og=True),
            image(f"{BASE}/1657757908_cancha.webp", mini("cancha.webp")),
            image(
                f"{BASE}/1657757910_e7.webp", ImageVariant(f"{BASE}/1657757910_mini_e7.webp", None)
            ),
        ],
        CAPITAL,
    )
    cover = media[0]
    assert (cover.url, cover.thumb_url) == (
        f"{BASE}/1657757599_e7.webp",
        f"{BASE}/1657757910_mini_e7.webp",
    )
    # The copy in the gallery is the same image: it is not shown twice.
    assert urls(media, MediaKind.IMAGE) == [
        f"{BASE}/1657757599_e7.webp",
        f"{BASE}/1657757908_cancha.webp",
    ]


def test_without_an_upload_prefix_a_name_with_another_prefix_is_another_image() -> None:
    media = media_from_candidates(
        [
            image(f"{BASE}/1_e7.webp", og=True),
            image(f"{BASE}/2_e7.webp", ImageVariant(f"{BASE}/2_mini_e7.webp", None)),
        ],
        replace(CAPITAL, upload_prefix=None),
    )
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/1_e7.webp", f"{BASE}/2_e7.webp"]
    assert media[0].thumb_url is None


def test_the_same_name_in_another_folder_is_another_image() -> None:
    media = media_from_candidates(
        [
            image(f"{BASE}/1_e7.webp", og=True),
            image(
                f"https://{HOST}/otros/2_e7.webp",
                ImageVariant(f"https://{HOST}/otros/2_mini_e7.webp", None),
            ),
        ],
        CAPITAL,
    )
    assert len(urls(media, MediaKind.IMAGE)) == 2
    assert media[0].thumb_url is None


def test_without_variants_the_og_image_is_the_cover_at_its_original_size() -> None:
    media = media_from_candidates(
        [image(f"{BASE}/a.webp"), image(f"{BASE}/og.webp", og=True)], POLICY
    )
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/og.webp", f"{BASE}/a.webp"]
    assert media[0].thumb_url is None


def test_without_og_image_nor_variants_the_first_gallery_image_is_the_cover() -> None:
    media = media_from_candidates([image(f"{BASE}/a.webp"), image(f"{BASE}/b.webp")], POLICY)
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/a.webp", f"{BASE}/b.webp"]


def test_an_invalid_og_image_is_ignored() -> None:
    media = media_from_candidates(
        [image("https://cdn.example/og.webp", og=True), image(f"{BASE}/a.webp")], POLICY
    )
    assert urls(media, MediaKind.IMAGE) == [f"{BASE}/a.webp"]


# Small variants


def test_the_smallest_variant_at_least_640_wide_is_chosen() -> None:
    candidate = image(
        f"{BASE}/plan.webp",
        ImageVariant(f"{BASE}/plan-300x169.webp", 300),
        ImageVariant(f"{BASE}/plan-1024x576.webp", 1024),
        ImageVariant(f"{BASE}/plan-768x432.webp", 768),
    )
    cover = only(media_from_candidates([candidate], POLICY))
    assert (cover.thumb_url, cover.thumb_width) == (f"{BASE}/plan-768x432.webp", 768)


def test_with_no_variant_reaching_640_the_widest_smaller_one_is_chosen() -> None:
    candidate = image(
        f"{BASE}/a.webp",
        ImageVariant(f"{BASE}/a-150x150.webp", 150),
        ImageVariant(f"{BASE}/a-420x280.webp", 420),
        ImageVariant(f"{BASE}/a-300x200.webp", 300),
    )
    assert only(media_from_candidates([candidate], POLICY)).thumb_url == f"{BASE}/a-420x280.webp"


def test_a_single_variant_without_width_is_taken() -> None:
    cover = only(media_from_candidates([image(f"{BASE}/a.webp", mini("a.webp"))], POLICY))
    assert (cover.thumb_url, cover.thumb_width) == (f"{BASE}/1_mini_a.webp", None)


def test_several_variants_without_width_are_ambiguous() -> None:
    candidate = image(f"{BASE}/a.webp", mini("a.webp"), mini("b.webp"))
    assert only(media_from_candidates([candidate], POLICY)).thumb_url is None


def test_a_variant_on_another_host_or_equal_to_the_large_image_is_not_used() -> None:
    candidate = image(
        f"{BASE}/a.webp",
        ImageVariant("https://cdn.example/a-768.webp", 768),
        ImageVariant(f"{BASE}/a.webp", 640),
    )
    rejected: list[str] = []
    media = media_from_candidates(
        [candidate], POLICY, on_reject=lambda url, _reason: rejected.append(url)
    )
    assert only(media).thumb_url is None
    assert rejected == ["https://cdn.example/a-768.webp"]


def test_the_policy_widths_apply_to_gallery_images_only() -> None:
    policy = MediaPolicy(
        image_hosts=frozenset({HOST}), tour_hosts=frozenset(), image_width=1000, thumb_width=350
    )
    media = media_from_candidates(
        [
            image(f"{BASE}/a.webp", mini("a.webp")),
            MediaCandidate(
                kind=MediaKind.FLOOR_PLAN,
                url=f"{BASE}/plan.webp",
                variants=(mini("plan.webp"),),
                unit_areas=(Decimal("67.36"), Decimal("61.61")),
            ),
        ],
        policy,
    )
    gallery, plan = media
    assert (gallery.width, gallery.thumb_width) == (1000, 350)
    assert (plan.width, plan.thumb_width, plan.thumb_url) == (
        None,
        None,
        f"{BASE}/1_mini_plan.webp",
    )


def test_a_width_on_the_page_beats_the_policy() -> None:
    policy = MediaPolicy(image_hosts=frozenset({HOST}), tour_hosts=frozenset(), thumb_width=420)
    candidate = image(f"{BASE}/a.webp", ImageVariant(f"{BASE}/a-768x512.webp", 768), width=2560)
    cover = only(media_from_candidates([candidate], policy))
    assert (cover.width, cover.thumb_width) == (2560, 768)


# Floor plans and unit type tours


def test_a_floor_plan_outside_a_unit_type_block_is_dropped() -> None:
    candidate = MediaCandidate(kind=MediaKind.FLOOR_PLAN, url=f"{BASE}/plan.webp")
    assert collect([candidate]) == [f"{BASE}/plan.webp"]


def test_a_unit_type_tour_is_not_repeated_as_a_project_tour() -> None:
    # Capital lists every block's tour again in #p_recorridos_360.
    areas = (Decimal("67.36"), Decimal("61.61"))
    media = media_from_candidates(
        [
            MediaCandidate(kind=MediaKind.TOUR, url=MATTERPORT),
            MediaCandidate(
                kind=MediaKind.TOUR, url="https://www.constructoracapital.com/panoramas360/x/"
            ),
            MediaCandidate(kind=MediaKind.TOUR, url=MATTERPORT, unit_areas=areas),
        ],
        POLICY,
    )
    project = [m for m in media if m.unit_areas is None]
    unit = [m for m in media if m.unit_areas is not None]
    assert [(m.url, m.position) for m in project] == [
        ("https://www.constructoracapital.com/panoramas360/x/", 0)
    ]
    assert [(m.url, m.position, m.unit_areas) for m in unit] == [(MATTERPORT, 1, areas)]


def test_unit_type_tours_do_not_count_for_the_project_tour_cap() -> None:
    project = [
        MediaCandidate(kind=MediaKind.TOUR, url=f"https://visualid-arq.com/{c}.html") for c in "abc"
    ]
    units = [
        MediaCandidate(
            kind=MediaKind.TOUR,
            url=f"https://my.matterport.com/show/?m={c * 11}",
            unit_areas=(Decimal(50 + i), None),
        )
        for i, c in enumerate("xyzw")
    ]
    media = media_from_candidates([*project, *units], POLICY)
    assert sum(1 for m in media if m.unit_areas is None) == MAX_TOURS
    assert sum(1 for m in media if m.unit_areas is not None) == 4
    assert sorted(m.position for m in media) == list(range(7))


def make_unit_type(built: str | None, private: str | None) -> UnitType:
    return UnitType(
        id=uuid4(),
        project_id=uuid4(),
        name="Tipo",
        built_area_m2=Decimal(built) if built else None,
        private_area_m2=Decimal(private) if private else None,
        bedrooms=None,
        bathrooms=None,
    )


def test_one_matching_unit_type_is_assigned() -> None:
    match = make_unit_type("67.36", "61.61")
    stored = [match, make_unit_type("73.12", "66.80")]
    assert unit_type_for_areas((Decimal("67.360"), None), stored) == match


def test_two_unit_types_with_the_block_area_get_nothing() -> None:
    stored = [make_unit_type("54.19", None), make_unit_type("54.19", "48.00")]
    assert unit_type_for_areas((Decimal("54.19"), None), stored) is None


def test_no_matching_unit_type_gets_nothing() -> None:
    assert unit_type_for_areas((Decimal("99.99"), None), [make_unit_type("67.36", None)]) is None


def test_the_private_area_matches_when_the_total_is_missing() -> None:
    match = make_unit_type(None, "61.61")
    stored = [match, make_unit_type("61.61", None)]
    assert unit_type_for_areas((None, Decimal("61.61")), stored) == match


def test_no_areas_match_nothing() -> None:
    assert unit_type_for_areas((None, None), [make_unit_type("67.36", "61.61")]) is None


# robots.txt


def test_allowed_media_drops_forbidden_images_and_renumbers_the_rest() -> None:
    media = media_from_candidates(
        [
            image(f"{BASE}/a.webp", mini("a.webp")),
            image(f"{BASE}/private/b.webp", mini("b.webp")),
            image(f"{BASE}/c.webp", ImageVariant(f"{BASE}/private/c-mini.webp", None)),
            MediaCandidate(
                kind=MediaKind.FLOOR_PLAN,
                url=f"{BASE}/private/plan.webp",
                unit_areas=(Decimal(60), None),
            ),
            MediaCandidate(kind=MediaKind.TOUR, url=MATTERPORT),
        ],
        POLICY,
    )
    kept = allowed_media(media, lambda url: "/private/" not in url)
    images = [(m.url, m.position, m.thumb_url) for m in kept if m.kind is MediaKind.IMAGE]
    assert images == [
        (f"{BASE}/a.webp", 0, f"{BASE}/1_mini_a.webp"),
        (f"{BASE}/c.webp", 1, None),
    ]
    assert urls(kept, MediaKind.FLOOR_PLAN) == []
    assert urls(kept, MediaKind.TOUR) == [MATTERPORT]
