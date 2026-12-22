"""Response models of the HTTP API, built from the domain read models."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from sobreplano.domain.catalog import HousingClass, Municipality, SaleStatus
from sobreplano.domain.listings import (
    AreaBasis,
    DeveloperSummary,
    FromPrice,
    LatestPrice,
    PricePoint,
    ProjectDetail,
    ProjectListing,
    ProjectPage,
    ProjectStatus,
    PublicationStatus,
    UnitTypeDetail,
    UnitTypeListing,
)
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.domain.pricing import ObservationSource
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    MinimumWage,
    PassageValidity,
)


class DeveloperOut(BaseModel):
    """Developer of a project."""

    name: str
    slug: str


class LocationOut(BaseModel):
    """WGS84 coordinates."""

    lat: float
    lon: float


class LatestPriceOut(BaseModel):
    """Most recent observed price of a unit type."""

    price_cop: int
    observed_on: date
    source: ObservationSource

    @classmethod
    def from_domain(cls, price: LatestPrice) -> "LatestPriceOut":
        return cls(price_cop=price.price_cop, observed_on=price.observed_on, source=price.source)


class FromPriceOut(BaseModel):
    """The project's own "Desde": the developer ties it to no unit type (SPEC 16).

    current is false when it was last seen before the developer's publication window.
    """

    price_cop: int
    observed_on: date
    current: bool

    @classmethod
    def from_domain(cls, price: FromPrice) -> "FromPriceOut":
        return cls(price_cop=price.price_cop, observed_on=price.observed_on, current=price.current)


class PricePointOut(BaseModel):
    """One observed price on one day: the first price of a unit type or a history entry."""

    price_cop: int
    observed_on: date
    source: ObservationSource

    @classmethod
    def from_domain(cls, point: PricePoint) -> "PricePointOut":
        return cls(price_cop=point.price_cop, observed_on=point.observed_on, source=point.source)


class MediaOut(BaseModel):
    """An image, tour, video or floor plan URL on the developer's own site (SPEC 14).

    Sobreplano stores no file: the browser loads each URL from the developer. thumb_url is
    the smaller copy the developer publishes, only for images and floor plans; the widths
    are in pixels, null when the page does not say them.
    """

    kind: MediaKind
    url: str
    thumb_url: str | None
    width: int | None
    thumb_width: int | None

    @classmethod
    def from_domain(cls, media: ProjectMedia) -> "MediaOut":
        return cls(
            kind=media.kind,
            url=media.url,
            thumb_url=media.thumb_url,
            width=media.width,
            thumb_width=media.thumb_width,
        )


class UnitTypeOut(BaseModel):
    """A unit type with its latest and first price; areas are numbers, not strings.

    status says whether the developer still publishes it: not_published and sold keep the
    last price seen, so read it as "last seen on observed_on", never as a current price.
    floor_plan and tour_url are null without one, for a project the developer no longer
    publishes, and for a developer that asked to take its media down.
    """

    id: UUID
    name: str
    private_area_m2: float | None
    built_area_m2: float | None
    bedrooms: int | None
    bathrooms: int | None
    latest_price: LatestPriceOut | None
    first_price: PricePointOut | None
    change_since_first_pct: float | None  # null without prices or with a single day of them
    price_per_m2_cop: int | None
    area_basis: AreaBasis
    status: PublicationStatus
    floor_plan: MediaOut | None
    tour_url: str | None

    @classmethod
    def from_domain(cls, unit_type: UnitTypeListing) -> "UnitTypeOut":
        return cls(
            id=unit_type.id,
            name=unit_type.name,
            private_area_m2=_to_float(unit_type.private_area_m2),
            built_area_m2=_to_float(unit_type.built_area_m2),
            bedrooms=unit_type.bedrooms,
            bathrooms=unit_type.bathrooms,
            latest_price=(
                None
                if unit_type.latest_price is None
                else LatestPriceOut.from_domain(unit_type.latest_price)
            ),
            first_price=(
                None
                if unit_type.first_price is None
                else PricePointOut.from_domain(unit_type.first_price)
            ),
            change_since_first_pct=unit_type.change_since_first_pct,
            price_per_m2_cop=unit_type.price_per_m2_cop,
            area_basis=unit_type.area_basis,
            status=unit_type.status,
            floor_plan=(
                None if unit_type.floor_plan is None else MediaOut.from_domain(unit_type.floor_plan)
            ),
            tour_url=unit_type.tour_url,
        )


class UnitTypeDetailOut(UnitTypeOut):
    """A unit type with its whole price history, oldest first."""

    history: list[PricePointOut]

    @classmethod
    def from_detail(cls, detail: UnitTypeDetail) -> "UnitTypeDetailOut":
        return cls(
            **UnitTypeOut.from_domain(detail.listing).model_dump(),
            history=[PricePointOut.from_domain(point) for point in detail.history],
        )


class ProjectBase(BaseModel):
    """Fields shared by the listing and the detail of a project.

    status is the first that applies: sold_out (its page says so), withdrawn (out of the
    developer's listing for 3 days of runs), current (a unit type or from_price is),
    not_published (one of them has an older price), no_price. In the listing it is computed
    from the unit types it carries. housing_class is what the developer's page declares, not
    a legal check. whatsapp_number is the sales room's, with the country code.

    media are the project's own images (the cover first), then tours, then videos, each in
    the developer's order. cover_image_url is the cover's small copy, or the cover itself.
    Both are empty for a not_published or withdrawn project and for a developer that asked to
    take its media down.
    """

    id: UUID
    slug: str
    name: str
    developer: DeveloperOut
    municipality: Municipality
    neighborhood: str | None
    location: LocationOut | None  # null while the developer publishes no map
    source_url: str
    status: ProjectStatus
    sale_status: SaleStatus
    housing_class: HousingClass
    from_price: FromPriceOut | None
    whatsapp_number: str | None
    cover_image_url: str | None
    media: list[MediaOut]


class ProjectOut(ProjectBase):
    """A project in the listing. With unit type filters, only the unit types that match."""

    unit_types: list[UnitTypeOut]

    @classmethod
    def from_domain(cls, project: ProjectListing) -> "ProjectOut":
        return cls(
            **_project_fields(project),
            unit_types=[UnitTypeOut.from_domain(unit_type) for unit_type in project.unit_types],
        )


class ProjectDetailOut(ProjectBase):
    """A project with all its unit types and their price history."""

    unit_types: list[UnitTypeDetailOut]

    @classmethod
    def from_domain(cls, detail: ProjectDetail) -> "ProjectDetailOut":
        return cls(
            **_project_fields(detail.project),
            unit_types=[UnitTypeDetailOut.from_detail(unit) for unit in detail.unit_types],
        )


class DeveloperSummaryOut(BaseModel):
    """A developer with its number of projects on sale."""

    slug: str
    name: str
    website_url: str
    projects: int

    @classmethod
    def from_domain(cls, summary: DeveloperSummary) -> "DeveloperSummaryOut":
        return cls(
            slug=summary.slug,
            name=summary.name,
            website_url=summary.website_url,
            projects=summary.projects,
        )


class FichaSourceOut(BaseModel):
    """A page a ficha cites, with the day it was read."""

    title: str
    url: str
    consulted_on: date


class PassageValidityOut(BaseModel):
    """A version of an article the advisor uses: when it rules and where it comes from, never
    its text (SPEC 15c)."""

    heading: str
    version: int
    valid_from: date
    valid_to: date | None
    amended_by: str | None
    source_url: str | None

    @classmethod
    def from_domain(cls, passage: PassageValidity) -> "PassageValidityOut":
        return cls(
            heading=passage.heading,
            version=passage.version,
            valid_from=passage.valid_from,
            valid_to=passage.valid_to,
            amended_by=passage.amended_by,
            source_url=passage.source_url,
        )


class RegulationDocumentOut(BaseModel):
    """A document of the regulations corpus, without its text (SPEC 15a). Its articles' versions
    and a ficha's sources are listed for /normas/ (SPEC 15c)."""

    slug: str
    kind: DocumentKind
    title: str
    number: str | None
    issuer: str
    issued_on: date | None
    status: DocumentStatus
    source_url: str  # for a ficha, the norm it rests on
    reviewed_on: date
    review_by: date | None
    sources: list[FichaSourceOut]
    passages: list[PassageValidityOut]

    @classmethod
    def from_domain(
        cls, document: LegalDocument, passages: Sequence[PassageValidity] = ()
    ) -> "RegulationDocumentOut":
        return cls(
            slug=document.slug,
            kind=document.kind,
            title=document.title,
            number=document.number,
            issuer=document.issuer,
            issued_on=document.issued_on,
            status=document.status,
            source_url=document.source_url,
            reviewed_on=document.reviewed_on,
            review_by=document.review_by,
            sources=[
                FichaSourceOut(title=s.title, url=s.url, consulted_on=s.consulted_on)
                for s in document.sources
            ],
            passages=[PassageValidityOut.from_domain(passage) for passage in passages],
        )


class MinimumWageOut(BaseModel):
    """The SMMLV of a year and the decree that set it (SPEC 15b)."""

    year: int
    amount_cop: int
    decree: str
    source_url: str

    @classmethod
    def from_domain(cls, wage: MinimumWage) -> "MinimumWageOut":
        return cls(
            year=wage.year,
            amount_cop=wage.amount_cop,
            decree=wage.decree,
            source_url=wage.source_url,
        )


def _project_fields(project: ProjectListing) -> dict[str, Any]:
    """The fields of ProjectBase, read from a listing."""
    return {
        "id": project.id,
        "slug": project.slug,
        "name": project.name,
        "developer": DeveloperOut(name=project.developer_name, slug=project.developer_slug),
        "municipality": project.municipality,
        "neighborhood": project.neighborhood,
        "location": (
            None
            if project.location is None
            else LocationOut(lat=project.location.lat, lon=project.location.lon)
        ),
        "source_url": project.source_url,
        "status": project.status,
        "sale_status": project.sale_status,
        "housing_class": project.housing_class,
        "from_price": (
            None if project.from_price is None else FromPriceOut.from_domain(project.from_price)
        ),
        "whatsapp_number": project.whatsapp_number,
        "cover_image_url": project.cover_image_url,
        "media": [MediaOut.from_domain(item) for item in project.media],
    }


class ProjectListResponse(BaseModel):
    """One page of projects; total counts all matches, ignoring limit and offset."""

    items: list[ProjectOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_domain(cls, page: ProjectPage, *, limit: int, offset: int) -> "ProjectListResponse":
        return cls(
            items=[ProjectOut.from_domain(item) for item in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )


def _to_float(value: Decimal | None) -> float | None:
    """Numeric(7, 2) areas as JSON numbers; Pydantic would serialize Decimal as text."""
    return None if value is None else float(value)
