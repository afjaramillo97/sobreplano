"""Unit tests for map-link coordinates, short links and data/locations.yaml."""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from pydantic import ValidationError

from sobreplano.domain.catalog import GeoPoint
from sobreplano.domain.errors import DomainValidationError, FetchError
from sobreplano.infrastructure.scraping.geo_links import (
    ShortMapLinks,
    location_from_links,
    point_from_map_url,
    short_map_link,
)
from sobreplano.infrastructure.scraping.manual_locations import manual_locations, read_locations

PELDAR = GeoPoint(lat=6.171977710068938, lon=-75.59416941716492)
PRIMAVELA = GeoPoint(lat=6.3296009, lon=-75.5595542)
MANUAL = {"ezzenti": GeoPoint(lat=6.2731, lon=-75.5871)}


def soup(*tags: str) -> BeautifulSoup:
    return BeautifulSoup(f"<html><body>{''.join(tags)}</body></html>", "html.parser")


def link(href: str) -> str:
    return f'<a href="{href}">Cómo llegar</a>'


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        (
            link(
                "https://www.google.com/maps/dir//6.3296009,-75.5595542/@6.3296009,-75.5595542,16z"
            ),
            PRIMAVELA,
        ),
        (
            link(
                "https://www.google.com.co/maps/place/6.171977710068938+-75.59416941716492"
                "/@6.171977710068938,-75.59416941716492,17z"
            ),
            PELDAR,
        ),
        (
            link(
                "https://www.waze.com/es-419/live-map/directions?utm_source=x&to=ll.6.3296009%2C-75.5595542"
            ),
            PRIMAVELA,
        ),
        (
            link(
                "https://ul.waze.com/ul?place=ChIJ5Q9kF1MvRI4RiH&ll=6.3296009%2C-75.5595542"
                "&navigate=yes&utm_campaign=default"
            ),
            PRIMAVELA,
        ),
        (
            '<iframe src="https://maps.google.com/maps?q=6.3296009,-75.5595542&output=embed"></iframe>',
            PRIMAVELA,
        ),
    ],
    ids=["google-dir", "google-place", "waze-to-ll", "waze-ul-ll", "loose-in-map-embed"],
)
def test_reads_each_kind_of_link(tag: str, expected: GeoPoint) -> None:
    assert location_from_links(soup(tag), "primavela", MANUAL) == expected


def test_google_wins_over_waze() -> None:
    waze = link("https://www.waze.com/live-map/directions?to=ll.6.3296009%2C-75.5595542")
    google = link("https://www.google.com.co/maps/place/6.171977710068938+-75.59416941716492/@x")
    assert location_from_links(soup(waze, google), "primavela", MANUAL) == PELDAR


def test_waze_place_id_has_no_coordinates() -> None:
    # Constructora Capital's Waze links name a Google place, not a point.
    waze = link(
        "https://www.waze.com/es/live-map/directions/co/antioquia/envigado/acento-ciudad-peldar"
        "?to=place.ChIJ1Y-YUACDRo4R_y8WWptUbfU"
    )
    assert location_from_links(soup(waze), "primavela", MANUAL) is None


def test_loose_numbers_outside_map_urls_are_ignored() -> None:
    other = link("https://example.com/precio?valor=6.3296009,-75.5595542")
    assert (
        location_from_links(soup(other, "<p>6.3296009,-75.5595542</p>"), "primavela", MANUAL)
        is None
    )


def test_no_links_gives_none() -> None:
    assert location_from_links(soup("<p>Ezzenti Apartamentos</p>"), "primavela", MANUAL) is None


def test_coordinates_outside_the_valley_raise() -> None:
    swapped = link("https://www.google.com/maps/dir//-75.5595542,6.3296009/@x")
    with pytest.raises(DomainValidationError, match="swapped"):
        location_from_links(soup(swapped), "primavela", MANUAL)


def test_a_location_set_by_hand_wins_over_the_page() -> None:
    google = link("https://www.google.com/maps/dir//6.3296009,-75.5595542/@x")
    assert location_from_links(soup(google), "ezzenti", MANUAL) == MANUAL["ezzenti"]
    assert location_from_links(soup("<p>Sin mapa</p>"), "ezzenti", MANUAL) == MANUAL["ezzenti"]


def test_the_locations_file_of_the_repo_is_valid() -> None:
    # Reading it checks every point's range, and that each entry has its source and date.
    assert isinstance(manual_locations(), dict)


def test_a_locations_entry_needs_its_source_and_date(tmp_path: Path) -> None:
    path = tmp_path / "locations.yaml"
    path.write_text("locations: {ezzenti: {lat: 6.2731, lon: -75.5871}}", encoding="utf-8")
    with pytest.raises(ValidationError):
        read_locations(path)
    path.write_text(
        "locations: {ezzenti: {lat: 6.2731, lon: -75.5871, source: x, reviewed_on: 2026-12-21}}",
        encoding="utf-8",
    )
    assert read_locations(path) == MANUAL


SHORT = "https://maps.app.goo.gl/jYGkWeYC"
PLACE_URL = (
    "https://www.google.com/maps/place/Sala+de+ventas/@6.2210000,-75.5770000,17z/data=!3m1!4b1"
    "!4m6!3m5!1s0x8e4428:0x1!8m2!3d6.2198588!4d-75.5751532!16s"
)


def test_only_googles_short_links_are_short_map_links() -> None:
    assert short_map_link(soup(link("https://bit.ly/x"), link(SHORT))) == SHORT
    assert short_map_link(soup(link("http://maps.app.goo.gl/x"))) is None
    assert short_map_link(soup(link("https://maps.app.goo.gl.evil.com/x"))) is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (PLACE_URL, GeoPoint(lat=6.2198588, lon=-75.5751532)),  # not the view's centre
        ("https://www.google.com/maps/@6.2210000,-75.5770000,17z", GeoPoint(6.221, -75.577)),
        ("https://www.google.com/search?q=/@6.2210000,-75.5770000", None),
        (PLACE_URL.replace("www.google.com", "google.example.com"), None),
        (PLACE_URL.replace("https", "http", 1), None),
    ],
    ids=["place", "view", "not-maps", "other-host", "not-https"],
)
def test_point_from_a_full_maps_url(url: str, expected: GeoPoint | None) -> None:
    assert point_from_map_url(url) == expected


class FakeReader:
    def __init__(self, target: str | FetchError | None) -> None:
        self.target = target

    def redirect_target(self, url: str) -> str | None:
        if isinstance(self.target, FetchError):
            raise self.target
        return self.target


def test_a_short_link_gives_the_point_it_redirects_to() -> None:
    assert ShortMapLinks(FakeReader(PLACE_URL)).resolve(SHORT) == GeoPoint(6.2198588, -75.5751532)


@pytest.mark.parametrize(
    "target",
    [
        None,
        FetchError("timeout"),
        "https://consent.google.com/x",
        "https://www.google.com/maps/@4.6500000,-74.0500000,17z",  # Bogotá
    ],
)
def test_a_short_link_that_fails_is_a_warning_not_an_error(
    target: str | FetchError | None, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING"):
        assert ShortMapLinks(FakeReader(target)).resolve(SHORT) is None
    assert SHORT in caplog.text
