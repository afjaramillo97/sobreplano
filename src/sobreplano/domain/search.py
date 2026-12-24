"""The rules of the site's search, for the searches people save (SPEC 17b).

The site searches in the browser (web/src/lib/search.ts); this is the same matching over the
same projects. Both pass the vectors of `search_vectors`: change a rule in both places.
"""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from sobreplano.domain.catalog import VIS_CLASSES, Municipality, SaleStatus
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.listings import (
    ProjectListing,
    ProjectStatus,
    PublicationStatus,
    UnitTypeListing,
)

Q_MAX_LENGTH = 80
ROOMS_MIN, ROOMS_MAX = 1, 5
PRICE_LIMIT = 1_000_000_000_000
AREA_LIMIT = 100_000
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

MUNICIPALITY_NAMES: dict[Municipality, str] = {
    Municipality.MEDELLIN: "Medellín",
    Municipality.BELLO: "Bello",
    Municipality.ITAGUI: "Itagüí",
    Municipality.ENVIGADO: "Envigado",
    Municipality.SABANETA: "Sabaneta",
    Municipality.LA_ESTRELLA: "La Estrella",
    Municipality.CALDAS: "Caldas",
    Municipality.COPACABANA: "Copacabana",
    Municipality.GIRARDOTA: "Girardota",
    Municipality.BARBOSA: "Barbosa",
}


@dataclass(frozen=True)
class SearchCriteria:
    """What a search asks for; the order, the map and the view are not part of it.

    Prices are pesos and areas whole square meters.

    Raises:
        DomainValidationError: if a value is out of its range, a minimum is above its
            maximum, or the developer is not a slug.
    """

    q: str = ""
    municipalities: tuple[Municipality, ...] = ()
    developer: str | None = None  # slug
    price_min: int | None = None
    price_max: int | None = None
    bedrooms_min: int | None = None
    bathrooms_min: int | None = None
    area_min: int | None = None
    area_max: int | None = None
    launch: bool = False
    vis: bool = False

    def __post_init__(self) -> None:
        if len(self.q) > Q_MAX_LENGTH:
            raise DomainValidationError(f"q must have at most {Q_MAX_LENGTH} characters")
        if self.developer is not None and not _SLUG.fullmatch(self.developer):
            raise DomainValidationError("developer must be a slug")
        ranges: dict[str, tuple[int | None, int, int]] = {
            "price_min": (self.price_min, 0, PRICE_LIMIT),
            "price_max": (self.price_max, 0, PRICE_LIMIT),
            "bedrooms_min": (self.bedrooms_min, ROOMS_MIN, ROOMS_MAX),
            "bathrooms_min": (self.bathrooms_min, ROOMS_MIN, ROOMS_MAX),
            "area_min": (self.area_min, 0, AREA_LIMIT),
            "area_max": (self.area_max, 0, AREA_LIMIT),
        }
        for name, (value, low, high) in ranges.items():
            if value is not None and not low <= value <= high:
                raise DomainValidationError(f"{name} must be between {low} and {high}")
        for name, low_value, high_value in (
            ("price", self.price_min, self.price_max),
            ("area", self.area_min, self.area_max),
        ):
            if low_value is not None and high_value is not None and low_value > high_value:
                raise DomainValidationError(f"{name}_min must be <= {name}_max")

    @property
    def is_empty(self) -> bool:
        """Whether it asks for nothing, so every project passes."""
        return self.normalized() == SearchCriteria()

    def normalized(self) -> "SearchCriteria":
        """The one way to write this search: single spaces, municipalities once and in order."""
        return SearchCriteria(
            q=" ".join(self.q.split()),
            municipalities=tuple(m for m in Municipality if m in self.municipalities),
            developer=self.developer,
            price_min=self.price_min,
            price_max=self.price_max,
            bedrooms_min=self.bedrooms_min,
            bathrooms_min=self.bathrooms_min,
            area_min=self.area_min,
            area_max=self.area_max,
            launch=self.launch,
            vis=self.vis,
        )

    @property
    def asks_rooms(self) -> bool:
        """Whether it asks for rooms or an area, which only a unit type can answer."""
        return any(
            value is not None
            for value in (self.bedrooms_min, self.bathrooms_min, self.area_min, self.area_max)
        )

    @property
    def asks_price(self) -> bool:
        """Whether it asks for a price range."""
        return self.price_min is not None or self.price_max is not None


def normalize_text(text: str) -> str:
    """Lower case, without accents and with single spaces: "Itagüí  " gives "itagui"."""
    decomposed = unicodedata.normalize("NFD", text)
    plain = "".join(c for c in decomposed if not unicodedata.category(c).startswith("M"))
    return " ".join(plain.lower().split())


def is_price_pending(project: ProjectListing) -> bool:
    """Whether it is a launch without a current price, had it one before or not."""
    return project.sale_status is SaleStatus.LAUNCH and project.status in (
        ProjectStatus.NOT_PUBLISHED,
        ProjectStatus.NO_PRICE,
    )


def is_offered(project: ProjectListing) -> bool:
    """Whether the site lists it: on sale, or a launch whose price is still to come."""
    return project.status in (ProjectStatus.CURRENT, ProjectStatus.NO_PRICE) or is_price_pending(
        project
    )


def matches_search(project: ProjectListing, criteria: SearchCriteria) -> bool:
    """Whether the site would show the project in that search.

    One current unit type must meet every price, room and area filter at once. Without any
    current unit type the project's own current "Desde" answers a price filter alone.
    """
    if not is_offered(project) or not _project_matches(project, criteria):
        return False
    if not (criteria.asks_price or criteria.asks_rooms):
        return True
    units = [u for u in project.unit_types if u.status is PublicationStatus.CURRENT]
    if any(_unit_matches(unit, criteria) for unit in units):
        return True
    own = project.from_price
    return (
        not units
        and own is not None
        and own.current
        and not criteria.asks_rooms
        and _within(own.price_cop, criteria.price_min, criteria.price_max)
    )


def _project_matches(project: ProjectListing, criteria: SearchCriteria) -> bool:
    text = normalize_text(
        " ".join(
            (
                project.name,
                project.neighborhood or "",
                MUNICIPALITY_NAMES[project.municipality],
                project.developer_name,
            )
        )
    )
    return (
        all(word in text for word in normalize_text(criteria.q).split())
        and (not criteria.municipalities or project.municipality in criteria.municipalities)
        and criteria.developer in (None, project.developer_slug)
        and (not criteria.launch or project.sale_status is SaleStatus.LAUNCH)
        and (not criteria.vis or project.housing_class in VIS_CLASSES)
    )


def _unit_matches(unit: UnitTypeListing, criteria: SearchCriteria) -> bool:
    area = unit.private_area_m2 if unit.private_area_m2 is not None else unit.built_area_m2
    return (
        unit.latest_price is not None
        and _within(unit.latest_price.price_cop, criteria.price_min, criteria.price_max)
        # A missing count never passes a minimum.
        and _within(unit.bedrooms, criteria.bedrooms_min, None)
        and _within(unit.bathrooms, criteria.bathrooms_min, None)
        and _within(area, criteria.area_min, criteria.area_max)
    )


def _within(value: int | Decimal | None, low: int | None, high: int | None) -> bool:
    if low is None and high is None:
        return True
    return value is not None and (low is None or value >= low) and (high is None or value <= high)
