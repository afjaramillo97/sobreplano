"""Developer media: which image, tour and video URLs a project page may show, and their rules.

Only URLs are kept. The browser asks the developer's own server for each file; Sobreplano never
downloads, stores nor transforms an image (constitution, principle 3).
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from urllib.parse import SplitResult, parse_qs, urlsplit, urlunsplit
from uuid import UUID

from sobreplano.domain.catalog import UnitType


class MediaKind(StrEnum):
    """What a media URL points to."""

    IMAGE = "image"
    TOUR = "tour"
    VIDEO = "video"
    FLOOR_PLAN = "floor_plan"


MAX_IMAGES, MAX_TOURS, MAX_VIDEOS = 15, 3, 2
MAX_FLOOR_PLANS = 12
MAX_MEDIA_URL_LENGTH = 500
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".avif")
THUMB_MIN_WIDTH = 640  # a card is 352 px wide: 640 covers 2x screens without the original

MATTERPORT_HOST = "my.matterport.com"
_MATTERPORT_ID = re.compile(r"[A-Za-z0-9]{11}")
_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com"})
_YOUTUBE_THUMB_PATH = re.compile(r"/vi/([^/]+)/[^/]+")
_UNSAFE_CHARS = frozenset("\"'<>")

type Areas = tuple[Decimal | None, Decimal | None]  # (total, private) of a unit type block
type RejectHook = Callable[[str, str], None]  # (url, reason)
type AllowsHook = Callable[[str], bool]


@dataclass(frozen=True)
class ImageVariant:
    """A smaller copy of an image that the developer itself publishes on the same page."""

    url: str
    width: int | None  # from a srcset `w` descriptor or a `-{W}x{H}` suffix; None if unknown


@dataclass(frozen=True)
class MediaCandidate:
    """A media URL as a site parser found it, before validation."""

    kind: MediaKind
    url: str  # the large image, the tour or the video
    width: int | None = None
    variants: tuple[ImageVariant, ...] = ()  # smaller versions published on the page
    # (total, private) area of the unit type block; only a unit type's floor plan or tour
    unit_areas: Areas | None = None
    unit_name: str | None = None  # the block's title, when the site has one
    # the page's og:image: the image the developer chose for the page, a cover candidate
    is_og_image: bool = False


@dataclass(frozen=True)
class ProjectMedia:
    """A validated media URL of a project, or of one of its unit types."""

    kind: MediaKind
    url: str  # already normalized and validated
    position: int  # order within its kind; image 0 is the cover
    unit_areas: Areas | None = None  # with unit_name, resolved to unit_type_id later
    unit_name: str | None = None
    unit_type_id: UUID | None = None  # set only for a unit type's floor plan or tour
    thumb_url: str | None = None
    width: int | None = None
    thumb_width: int | None = None


@dataclass(frozen=True)
class MediaPolicy:
    """What one developer's site may link to, and the fixed sizes its page does not state."""

    image_hosts: frozenset[str]  # e.g. {"www.constructoracapital.com"}
    tour_hosts: frozenset[str]  # e.g. {"my.matterport.com", "visualid-arq.com"}
    # Fixed widths measured once by hand (SPEC 14, step 1). Gallery images only, never plans.
    image_width: int | None = None  # the large image (Capital: 1000)
    thumb_width: int | None = None  # its small variant (Capital: 350, Londoño Gómez: 420)
    # The og:image is always the cover, even at its original size (Capital, SPEC 14 step 13).
    # Without it, the og:image only when the gallery has it with a small variant.
    cover_from_og: bool = False
    # What the site prepends to a file name on each upload (Capital: a timestamp, r"^\d+_"), so
    # the og:image and its copy in the gallery are recognized as one image.
    upload_prefix: re.Pattern[str] | None = None


def media_from_candidates(
    candidates: Iterable[MediaCandidate],
    policy: MediaPolicy,
    *,
    index_images: bool = True,
    on_reject: RejectHook | None = None,
) -> tuple[ProjectMedia, ...]:
    """Validated media of one page: images (cover first), tours, videos, then floor plans.

    Invalid URLs are dropped and reported to `on_reject`. With `index_images` False (a
    `noimageindex` or `none` robots meta) no image nor floor plan is kept; tours and videos are.
    """
    reject: RejectHook = on_reject or _ignore
    by_kind: dict[MediaKind, list[MediaCandidate]] = {kind: [] for kind in MediaKind}
    for candidate in candidates:
        by_kind[candidate.kind].append(candidate)
    images: list[ProjectMedia] = []
    floor_plans: list[ProjectMedia] = []
    if index_images:
        images = _images(by_kind[MediaKind.IMAGE], policy, reject)
        floor_plans = _floor_plans(by_kind[MediaKind.FLOOR_PLAN], policy, reject)
    tours = _tours(by_kind[MediaKind.TOUR], policy, reject)
    videos = _videos(by_kind[MediaKind.VIDEO], reject)
    return (*images, *tours, *videos, *floor_plans)


def unit_type_for_areas(areas: Areas, stored: Iterable[UnitType]) -> UnitType | None:
    """The one stored unit type whose built or private area matches to two decimals.

    Same rule as `unit_types_with_same_area`. None when none or several match: a plan on the
    wrong unit type is worse than no plan.
    """
    total, private = areas
    matches = [
        unit_type
        for unit_type in stored
        if _same_area(unit_type.built_area_m2, total)
        or _same_area(unit_type.private_area_m2, private)
    ]
    return matches[0] if len(matches) == 1 else None


def allowed_media(media: Iterable[ProjectMedia], allows: AllowsHook) -> tuple[ProjectMedia, ...]:
    """Media without the images and plans robots.txt forbids, images renumbered from 0.

    A forbidden small variant only clears `thumb_url`. Tours and videos are links, not
    images, so they are kept as they are.
    """
    kept: list[ProjectMedia] = []
    image_position = 0
    for item in media:
        if item.kind not in (MediaKind.IMAGE, MediaKind.FLOOR_PLAN):
            kept.append(item)
            continue
        if not allows(item.url):
            continue
        if item.thumb_url is not None and not allows(item.thumb_url):
            item = replace(item, thumb_url=None, thumb_width=None)
        if item.kind is MediaKind.IMAGE:
            item = replace(item, position=image_position)
            image_position += 1
        kept.append(item)
    return tuple(kept)


def image_url(url: str, policy: MediaPolicy) -> str | None:
    """The URL if it is a safe https image on one of the site's image hosts, else None."""
    parts = _https_parts(url)
    if parts is None or parts.hostname not in policy.image_hosts:
        return None
    # Capital's "…-cw2.jpg.webp" ends in .webp, which is what counts.
    if not parts.path.lower().endswith(IMAGE_EXTENSIONS):
        return None
    return url


def tour_url(url: str, policy: MediaPolicy) -> str | None:
    """The normalized tour URL on one of the site's tour hosts, else None.

    Matterport keeps only its model id; any other host loses its query string.
    """
    parts = _https_parts(url)
    if parts is None or parts.hostname not in policy.tour_hosts:
        return None
    if parts.hostname == MATTERPORT_HOST:
        ids = parse_qs(parts.query).get("m", [])
        if parts.path not in ("/show", "/show/") or len(ids) != 1:
            return None
        if not _MATTERPORT_ID.fullmatch(ids[0]):
            return None
        return f"https://{MATTERPORT_HOST}/show/?m={ids[0]}"
    return urlunsplit(("https", parts.netloc, parts.path, "", ""))


def youtube_id(url: str) -> str | None:
    """The 11-character video id of an embed, watch, youtu.be or img.youtube.com URL."""
    parts = _https_parts(url)
    if parts is None:
        return None
    host, path = parts.hostname, parts.path
    candidate: str | None = None
    if host in _YOUTUBE_HOSTS and path.startswith("/embed/"):
        candidate = path.removeprefix("/embed/")
    elif host in _YOUTUBE_HOSTS and path == "/watch":
        values = parse_qs(parts.query).get("v", [])
        candidate = values[0] if len(values) == 1 else None
    elif host == "youtu.be":
        candidate = path.removeprefix("/")
    elif host == "img.youtube.com":
        match = _YOUTUBE_THUMB_PATH.fullmatch(path)
        candidate = match.group(1) if match else None
    if candidate is None or not _YOUTUBE_ID.fullmatch(candidate):
        return None
    return candidate


def _images(
    candidates: list[MediaCandidate], policy: MediaPolicy, reject: RejectHook
) -> list[ProjectMedia]:
    og: ProjectMedia | None = None
    gallery: dict[str, ProjectMedia] = {}
    for candidate in candidates:
        resolved = _resolve_image(candidate, policy, reject)
        if resolved is None:
            continue
        if candidate.is_og_image:
            og = og or resolved
        elif resolved.url not in gallery:
            gallery[resolved.url] = resolved
    cover, twin = _cover(og, list(gallery.values()), policy)
    if cover is None:
        return []
    rest = [image for image in gallery.values() if image.url not in {cover.url, twin}]
    ordered = [cover, *rest][:MAX_IMAGES]
    return [replace(image, position=index) for index, image in enumerate(ordered)]


def _cover(
    og: ProjectMedia | None, gallery: list[ProjectMedia], policy: MediaPolicy
) -> tuple[ProjectMedia | None, str | None]:
    """The cover, and the URL of its copy in the gallery (dropped there) if it has one.

    The og:image, with the small variant of its copy in the gallery: always with
    `cover_from_og` (its original if it has no copy with one), else only when that copy has a
    small variant. Otherwise the first gallery image with one; else the og:image at its original
    size; else the first gallery image.
    """
    with_thumb = [image for image in gallery if image.thumb_url is not None]
    if og is not None:
        twins = [image for image in gallery if _same_file(image.url, og.url, policy)]
        twin = next((image for image in twins if image.thumb_url is not None), None)
        if twin is not None:
            if twin.url == og.url:
                return twin, twin.url
            return replace(og, thumb_url=twin.thumb_url, thumb_width=twin.thumb_width), twin.url
        if policy.cover_from_og or not with_thumb:
            return og, (twins[0].url if twins else None)
    if with_thumb:
        return with_thumb[0], None
    return (gallery[0], None) if gallery else (None, None)


def _same_file(a: str, b: str, policy: MediaPolicy) -> bool:
    if a == b:
        return True
    if policy.upload_prefix is None:
        return False
    folder_a, _, name_a = a.rpartition("/")
    folder_b, _, name_b = b.rpartition("/")
    strip = policy.upload_prefix.sub
    return folder_a == folder_b and strip("", name_a, count=1) == strip("", name_b, count=1)


def _floor_plans(
    candidates: list[MediaCandidate], policy: MediaPolicy, reject: RejectHook
) -> list[ProjectMedia]:
    plans: dict[str, ProjectMedia] = {}
    for candidate in candidates:
        if candidate.unit_areas is None:
            reject(candidate.url, "floor plan outside a unit type block")
            continue
        resolved = _resolve_image(candidate, policy, reject)
        if resolved is not None and resolved.url not in plans:
            plans[resolved.url] = resolved
    ordered = list(plans.values())[:MAX_FLOOR_PLANS]
    return [replace(plan, position=index) for index, plan in enumerate(ordered)]


def _tours(
    candidates: list[MediaCandidate], policy: MediaPolicy, reject: RejectHook
) -> list[ProjectMedia]:
    unit_tours: dict[str, MediaCandidate] = {}
    project_tours: list[str] = []
    for candidate in candidates:
        url = tour_url(candidate.url, policy)
        if url is None:
            reject(candidate.url, "not a tour on an allowed host")
        elif candidate.unit_areas is not None:
            unit_tours.setdefault(url, candidate)
        elif url not in project_tours:
            project_tours.append(url)
    # A tour that a unit type block also links belongs to that unit type only.
    project_tours = [url for url in project_tours if url not in unit_tours][:MAX_TOURS]
    tours = [
        ProjectMedia(kind=MediaKind.TOUR, url=url, position=index)
        for index, url in enumerate(project_tours)
    ]
    # Unit type tours share the kind, so their positions follow the project's.
    tours += [
        ProjectMedia(
            kind=MediaKind.TOUR,
            url=url,
            position=len(project_tours) + index,
            unit_areas=candidate.unit_areas,
            unit_name=candidate.unit_name,
        )
        for index, (url, candidate) in enumerate(unit_tours.items())
    ]
    return tours


def _videos(candidates: list[MediaCandidate], reject: RejectHook) -> list[ProjectMedia]:
    ids: list[str] = []
    for candidate in candidates:
        video = youtube_id(candidate.url)
        if video is None:
            reject(candidate.url, "not a YouTube video URL")
        elif video not in ids:
            ids.append(video)
    return [
        ProjectMedia(
            kind=MediaKind.VIDEO, url=f"https://www.youtube.com/watch?v={video}", position=index
        )
        for index, video in enumerate(ids[:MAX_VIDEOS])
    ]


def _resolve_image(
    candidate: MediaCandidate, policy: MediaPolicy, reject: RejectHook
) -> ProjectMedia | None:
    url = image_url(candidate.url, policy)
    if url is None:
        reject(candidate.url, "not an image on an allowed host")
        return None
    gallery = candidate.kind is MediaKind.IMAGE
    width = candidate.width or (policy.image_width if gallery else None)
    variants: list[ImageVariant] = []
    for variant in candidate.variants:
        variant_url = image_url(variant.url, policy)
        if variant_url is None:
            reject(variant.url, "small variant not an image on an allowed host")
        elif variant_url != url and all(v.url != variant_url for v in variants):
            variants.append(
                ImageVariant(
                    variant_url, variant.width or (policy.thumb_width if gallery else None)
                )
            )
    thumb = _pick_variant(variants)
    return ProjectMedia(
        kind=candidate.kind,
        url=url,
        position=0,
        unit_areas=candidate.unit_areas,
        unit_name=candidate.unit_name,
        thumb_url=thumb.url if thumb else None,
        width=width,
        thumb_width=thumb.width if thumb else None,
    )


def _pick_variant(variants: list[ImageVariant]) -> ImageVariant | None:
    # The smallest at least THUMB_MIN_WIDTH wide; else the widest smaller one; with no width
    # known, only a single published variant is taken (Capital's mini_).
    known = [v for v in variants if v.width is not None]
    wide = [v for v in known if (v.width or 0) >= THUMB_MIN_WIDTH]
    if wide:
        return min(wide, key=lambda v: v.width or 0)
    if known:
        return max(known, key=lambda v: v.width or 0)
    return variants[0] if len(variants) == 1 else None


def _https_parts(url: str) -> SplitResult | None:
    if len(url) > MAX_MEDIA_URL_LENGTH:
        return None
    if any(char.isspace() or char in _UNSAFE_CHARS for char in url) or "#" in url:
        return None
    try:
        parts = urlsplit(url)
        port = parts.port  # raises ValueError on a malformed port
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or port is not None:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return parts


def _same_area(a: Decimal | None, b: Decimal | None) -> bool:
    cent = Decimal("0.01")
    return a is not None and b is not None and a.quantize(cent) == b.quantize(cent)


def _ignore(url: str, reason: str) -> None:
    del url, reason
