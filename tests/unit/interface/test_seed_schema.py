"""Unit tests for the seed file schema; the data below is fictitious test data."""

import copy
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sobreplano.interface.cli.seed_schema import SeedFile

VALID: dict[str, Any] = {
    "projects": [
        {
            "developer": {
                "name": "Constructora Ficticia",
                "slug": "ficticia",
                "website_url": "https://example.com",
            },
            "name": "Proyecto Ficticio",
            "slug": "proyecto-ficticio",
            "municipality": "sabaneta",
            "neighborhood": "Centro",
            "lat": 6.15,
            "lon": -75.61,
            "source_url": "https://example.com/proyecto",
            "unit_types": [
                {
                    "name": "Tipo A",
                    "private_area_m2": 55.5,
                    "bedrooms": 2,
                    "bathrooms": 2,
                    "observation": {
                        "price_cop": 320000000,
                        "observed_at": "2026-10-28T10:00:00-05:00",
                        "source_url": "https://example.com/proyecto",
                    },
                }
            ],
        }
    ]
}


def parse(data: dict[str, Any]) -> SeedFile:
    return SeedFile.model_validate(data)


_DELETE = object()


def with_change(path: list[str | int], value: object) -> dict[str, Any]:
    """A copy of VALID with the value at path (relative to the first project) replaced."""
    data = copy.deepcopy(VALID)
    target: Any = data["projects"][0]
    for key in path[:-1]:
        target = target[key]
    if value is _DELETE:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return data


def test_valid_file_parses() -> None:
    assert parse(VALID).projects[0].slug == "proyecto-ficticio"


@pytest.mark.parametrize(
    ("path", "value"),
    [
        pytest.param(["unit_types"], [], id="no-unit-types"),
        pytest.param(["lat"], -75.61, id="swapped-coordinates"),
        pytest.param(["municipality"], "bogota", id="unknown-municipality"),
        pytest.param(["slug"], "Con Espacios", id="bad-slug"),
        pytest.param(["source_url"], "no-es-url", id="bad-url"),
        pytest.param(["extra_field"], 1, id="unknown-field"),
        pytest.param(["unit_types", 0, "observation", "price_cop"], 0, id="zero-price"),
        pytest.param(
            ["unit_types", 0, "observation", "observed_at"],
            "2026-10-28T10:00:00",
            id="naive-datetime",
        ),
        pytest.param(["unit_types", 0, "private_area_m2"], _DELETE, id="no-areas"),
        pytest.param(["unit_types", 0, "private_area_m2"], 0, id="zero-area"),
    ],
)
def test_invalid_files_are_rejected(path: list[str | int], value: object) -> None:
    with pytest.raises(ValidationError):
        parse(with_change(path, value))


def test_duplicate_unit_type_names_are_rejected() -> None:
    data = copy.deepcopy(VALID)
    unit_types: list[Any] = data["projects"][0]["unit_types"]
    unit_types.append(copy.deepcopy(unit_types[0]))
    with pytest.raises(ValidationError):
        parse(data)


def test_duplicate_project_slugs_are_rejected() -> None:
    data = copy.deepcopy(VALID)
    data["projects"].append(copy.deepcopy(data["projects"][0]))
    with pytest.raises(ValidationError):
        parse(data)


def test_same_developer_in_two_projects_must_match() -> None:
    data = copy.deepcopy(VALID)
    second = copy.deepcopy(data["projects"][0])
    second["slug"] = "otro-proyecto"
    second["developer"]["name"] = "Otro nombre"
    data["projects"].append(second)
    with pytest.raises(ValidationError):
        parse(data)


def observation(observed_at: str, price_cop: int = 300_000_000) -> dict[str, Any]:
    return {
        "price_cop": price_cop,
        "observed_at": observed_at,
        "source_url": "https://example.com/proyecto",
    }


def test_history_comes_before_the_latest_observation() -> None:
    data = with_change(
        ["unit_types", 0, "history"],
        [observation("2026-09-07T10:00:00-05:00"), observation("2026-10-05T10:00:00-05:00")],
    )
    unit_type = parse(data).projects[0].unit_types[0]
    assert [o.observed_at.month for o in unit_type.observations()] == [9, 10, 10]
    assert unit_type.observations()[-1].observed_at.day == 28


@pytest.mark.parametrize(
    "history",
    [
        pytest.param(["2026-10-28T10:00:00-05:00"], id="same-date-as-latest"),
        pytest.param(["2026-11-01T10:00:00-05:00"], id="after-latest"),
        pytest.param(["2026-10-05T10:00:00-05:00", "2026-09-07T10:00:00-05:00"], id="not-in-order"),
    ],
)
def test_history_out_of_order_is_rejected(history: list[str]) -> None:
    with pytest.raises(ValidationError, match="date order"):
        parse(with_change(["unit_types", 0, "history"], [observation(d) for d in history]))


def test_unit_type_without_price_has_no_observations() -> None:
    data = with_change(["unit_types", 0, "observation"], _DELETE)
    assert parse(data).projects[0].unit_types[0].observations() == []


def test_history_without_latest_observation_is_rejected() -> None:
    data = with_change(["unit_types", 0, "observation"], _DELETE)
    data["projects"][0]["unit_types"][0]["history"] = [observation("2026-09-07T10:00:00-05:00")]
    with pytest.raises(ValidationError, match="no observation"):
        parse(data)


def test_project_without_coordinates_has_no_location() -> None:
    data = with_change(["lat"], _DELETE)
    del data["projects"][0]["lon"]
    assert parse(data).projects[0].location() is None


def test_only_one_coordinate_is_rejected() -> None:
    with pytest.raises(ValidationError, match="both lat and lon"):
        parse(with_change(["lon"], _DELETE))


# Media (SPEC 14)


def with_media(media: list[dict[str, str]], **unit_media: str) -> dict[str, Any]:
    data = copy.deepcopy(VALID)
    data["projects"][0]["media"] = media
    data["projects"][0]["unit_types"][0] |= unit_media
    return data


@pytest.mark.parametrize(
    "url",
    [
        "https://www.constructoracapital.com/web_datas/a.webp",
        "http://127.0.0.1:4410/portada.webp",
    ],
)
def test_https_and_the_local_test_server_are_accepted(url: str) -> None:
    project = parse(with_media([{"kind": "image", "url": url}], floor_plan=url)).projects[0]
    assert project.has_media()


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/a.webp",
        "http://127.0.0.1:8000/a.webp",
        "http://localhost:4410/a.webp",
        "javascript:alert(1)",
        "https://example.com/a b.webp",
        "https://example.com/a.webp#x",
        "https://example.com/" + "a" * 500,
    ],
)
def test_other_media_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        parse(with_media([{"kind": "image", "url": url}]))
    with pytest.raises(ValidationError):
        parse(with_media([], floor_plan=url))


def test_a_floor_plan_goes_on_its_unit_type_not_in_the_project_media() -> None:
    with pytest.raises(ValidationError, match="floor_plan"):
        parse(with_media([{"kind": "floor_plan", "url": "https://example.com/p.webp"}]))


def test_a_repeated_tour_is_rejected() -> None:
    tour = "https://my.matterport.com/show/?m=iqH19cR3bgj"
    with pytest.raises(ValidationError, match="repeated"):
        parse(with_media([{"kind": "tour", "url": tour}], tour_url=tour))


def test_media_are_numbered_within_each_kind_and_unit_tours_follow() -> None:
    project = parse(
        with_media(
            [
                {"kind": "image", "url": "https://example.com/a.webp"},
                {"kind": "image", "url": "https://example.com/b.webp"},
                {"kind": "tour", "url": "https://visualid-arq.com/x/"},
            ],
            floor_plan="https://example.com/p.webp",
            tour_url="https://my.matterport.com/show/?m=iqH19cR3bgj",
        )
    ).projects[0]
    unit_id = uuid4()

    media = project.to_media({"Tipo A": unit_id})

    assert [(m.kind.value, m.position, m.unit_type_id) for m in media] == [
        ("image", 0, None),
        ("image", 1, None),
        ("tour", 0, None),
        ("floor_plan", 0, unit_id),
        ("tour", 1, unit_id),
    ]


def test_a_project_without_media_does_not_touch_stored_ones() -> None:
    assert not parse(copy.deepcopy(VALID)).projects[0].has_media()
