"""Hand-kept project coordinates (data/locations.yaml), for pages with no usable map."""

from datetime import date
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from sobreplano.domain.catalog import GeoPoint

FILE = Path("data") / "locations.yaml"


class ManualLocation(BaseModel):
    """One entry: the point, where it was checked and when."""

    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float
    source: str = Field(min_length=1)  # the address or map the developer publishes
    reviewed_on: date


class LocationsFile(BaseModel):
    """data/locations.yaml: entries by project slug."""

    model_config = ConfigDict(extra="forbid")

    locations: dict[str, ManualLocation]


def read_locations(path: Path) -> dict[str, GeoPoint]:
    """The points of a locations file by project slug.

    Raises:
        OSError: if the file cannot be read.
        pydantic.ValidationError: if an entry lacks a field or has an unknown one.
        DomainValidationError: if a point falls outside the Aburrá Valley.
    """
    parsed = LocationsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return {
        slug: GeoPoint(lat=entry.lat, lon=entry.lon) for slug, entry in parsed.locations.items()
    }


@cache
def manual_locations() -> dict[str, GeoPoint]:
    """The repo's locations file, read once.

    It sits next to src/ in the repo and next to the package in the Lambda image.

    Raises:
        FileNotFoundError: if it is in neither place.
    """
    parents = Path(__file__).resolve().parents
    for root in (parents[4], parents[3]):
        if (root / FILE).is_file():
            return read_locations(root / FILE)
    raise FileNotFoundError(FILE)
