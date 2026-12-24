"""Catalog entities: developers, projects and their unit types."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sobreplano.domain.errors import DomainValidationError


class Municipality(StrEnum):
    """Municipalities of the Aburrá Valley; values are the slugs stored in the database."""

    MEDELLIN = "medellin"
    BELLO = "bello"
    ITAGUI = "itagui"
    ENVIGADO = "envigado"
    SABANETA = "sabaneta"
    LA_ESTRELLA = "la_estrella"
    CALDAS = "caldas"
    COPACABANA = "copacabana"
    GIRARDOTA = "girardota"
    BARBOSA = "barbosa"


class SaleStatus(StrEnum):
    """What the developer's page says about the sale of a project (SPEC 16)."""

    LAUNCH = "launch"
    SELLING = "selling"
    SOLD_OUT = "sold_out"
    NOT_HOUSING = "not_housing"  # offices or lots, or a page that no longer has a project
    UNKNOWN = "unknown"


class HousingClass(StrEnum):
    """Whether the developer announces a project as VIS or VIP; its word, never a ruling."""

    VIS = "vis"
    VIP = "vip"
    VIS_VIP = "vis_vip"
    NO_VIS = "no_vis"
    UNKNOWN = "unknown"


VIS_CLASSES = frozenset({HousingClass.VIS, HousingClass.VIP, HousingClass.VIS_VIP})
# VIS price cap in minimum wages. All ten municipalities are in the Aburrá Valley, an
# urban agglomeration of over a million people, where the cap is 150 and not 135.
VIS_CAP_SMMLV: dict[Municipality, int] = dict.fromkeys(Municipality, 150)


def vis_cap_cop(minimum_wage_cop: int, municipality: Municipality) -> int:
    """The VIS price cap of a municipality in pesos, with that minimum wage."""
    return VIS_CAP_SMMLV[municipality] * minimum_wage_cop


def exceeds_vis_cap(price_cop: int, minimum_wage_cop: int, municipality: Municipality) -> bool:
    """Whether a price is above the VIS cap of its municipality with that minimum wage.

    For the catalog health report and the news about the wage: a project announced as VIS is
    never reclassified because of it.
    """
    return price_cop > vis_cap_cop(minimum_wage_cop, municipality)


@dataclass(frozen=True)
class GeoPoint:
    """A WGS84 point inside the Aburrá Valley.

    Raises:
        DomainValidationError: if lat or lon fall outside the valley's bounding box.
    """

    lat: float
    lon: float

    def __post_init__(self) -> None:
        # The range check catches the classic mistake of swapping lat and lon.
        if not 5.95 <= self.lat <= 6.60:
            raise DomainValidationError(
                f"lat {self.lat} outside the Aburrá Valley (5.95 to 6.60); lat and lon swapped?"
            )
        if not -75.80 <= self.lon <= -75.20:
            raise DomainValidationError(
                f"lon {self.lon} outside the Aburrá Valley (-75.80 to -75.20); lat and lon swapped?"
            )


@dataclass(frozen=True)
class Developer:
    """A construction company that sells off-plan projects."""

    id: UUID
    name: str
    slug: str
    website_url: str
    # False when the developer asked to take its images down: the API then returns no media
    media_allowed: bool = True


@dataclass(frozen=True)
class Project:
    """An off-plan housing project by one developer."""

    id: UUID
    developer_id: UUID
    name: str
    slug: str
    municipality: Municipality
    neighborhood: str | None
    location: GeoPoint | None  # None while the developer publishes no map
    source_url: str
    sale_status: SaleStatus = SaleStatus.UNKNOWN
    housing_class: HousingClass = HousingClass.UNKNOWN
    # The last day the developer's listing had it; None if no run has seen it there.
    last_listed_on: date | None = None
    # The sales line the developer publishes: digits with the country code, never a person's.
    whatsapp_number: str | None = None


@dataclass(frozen=True)
class UnitType:
    """A floor-plan type inside a project; prices are observed per unit type.

    Raises:
        DomainValidationError: if both areas are missing or any given area is not > 0.
    """

    id: UUID
    project_id: UUID
    name: str
    private_area_m2: Decimal | None
    built_area_m2: Decimal | None  # at least one of the two areas must be present
    bedrooms: int | None  # None when the listing does not publish it
    bathrooms: int | None
    sold_on: date | None = None  # the day its page first said "Vendido"; None while on sale

    def __post_init__(self) -> None:
        if self.private_area_m2 is None and self.built_area_m2 is None:
            raise DomainValidationError("a unit type needs private_area_m2 or built_area_m2")
        for label, area in (
            ("private_area_m2", self.private_area_m2),
            ("built_area_m2", self.built_area_m2),
        ):
            if area is not None and area <= 0:
                raise DomainValidationError(f"{label} must be > 0, got {area}")
