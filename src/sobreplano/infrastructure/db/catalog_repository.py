"""SQLAlchemy implementation of CatalogRepository."""

from collections.abc import Sequence
from datetime import date
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.orm import Session

from sobreplano.domain.catalog import (
    Developer,
    GeoPoint,
    HousingClass,
    Project,
    SaleStatus,
    UnitType,
)
from sobreplano.domain.media import ProjectMedia
from sobreplano.infrastructure.db.geo import LAT, LON, to_geo_point, to_wkt_point
from sobreplano.infrastructure.db.models import (
    DeveloperRow,
    ProjectMediaRow,
    ProjectRow,
    UnitTypeRow,
)


def _to_developer(row: DeveloperRow) -> Developer:
    return Developer(
        id=row.id,
        name=row.name,
        slug=row.slug,
        website_url=row.website_url,
        media_allowed=row.media_allowed,
    )


def _to_project(row: ProjectRow, lat: float | None, lon: float | None) -> Project:
    return Project(
        id=row.id,
        developer_id=row.developer_id,
        name=row.name,
        slug=row.slug,
        municipality=row.municipality,
        neighborhood=row.neighborhood,
        location=to_geo_point(lat, lon),
        source_url=row.source_url,
        sale_status=row.sale_status,
        housing_class=row.housing_class,
        last_listed_on=row.last_listed_on,
        whatsapp_number=row.whatsapp_number,
    )


def _to_unit_type(row: UnitTypeRow) -> UnitType:
    return UnitType(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        private_area_m2=row.private_area_m2,
        built_area_m2=row.built_area_m2,
        bedrooms=row.bedrooms,
        bathrooms=row.bathrooms,
        sold_on=row.sold_on,
    )


class SqlCatalogRepository:
    """Stores developers, projects and unit types in Postgres.

    Writes are flushed so constraint violations surface at the call site, but never committed:
    whoever opens the session decides when to commit.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_developer(self, developer: Developer) -> None:
        """Insert a developer; the slug must be unique."""
        self._session.add(
            DeveloperRow(
                id=developer.id,
                name=developer.name,
                slug=developer.slug,
                website_url=developer.website_url,
                media_allowed=developer.media_allowed,
            )
        )
        self._session.flush()

    def get_developer_by_slug(self, slug: str) -> Developer | None:
        """Return the developer with this slug, or None."""
        row = self._session.scalars(
            select(DeveloperRow).where(DeveloperRow.slug == slug)
        ).one_or_none()
        return None if row is None else _to_developer(row)

    def add_project(self, project: Project) -> None:
        """Insert a project; the slug must be unique and the developer must exist."""
        self._session.add(
            ProjectRow(
                id=project.id,
                developer_id=project.developer_id,
                name=project.name,
                slug=project.slug,
                municipality=project.municipality,
                neighborhood=project.neighborhood,
                location=None if project.location is None else to_wkt_point(project.location),
                source_url=project.source_url,
                sale_status=project.sale_status,
                housing_class=project.housing_class,
                last_listed_on=project.last_listed_on,
                whatsapp_number=project.whatsapp_number,
            )
        )
        self._session.flush()

    def get_project_by_slug(self, slug: str) -> Project | None:
        """Return the project with this slug, or None."""
        result = self._session.execute(
            select(ProjectRow, LAT, LON).where(ProjectRow.slug == slug)
        ).one_or_none()
        return None if result is None else _to_project(*result)

    def get_project_by_source_url(self, url: str) -> Project | None:
        """Return the oldest project whose source_url is this URL, or None."""
        result = self._session.execute(
            select(ProjectRow, LAT, LON)
            .where(ProjectRow.source_url == url)
            .order_by(ProjectRow.created_at, ProjectRow.id)
            .limit(1)
        ).one_or_none()
        return None if result is None else _to_project(*result)

    def update_project_location(self, project_id: UUID, location: GeoPoint) -> None:
        """Set a project's location; used when a page publishes the map it lacked."""
        self._session.execute(
            update(ProjectRow)
            .where(ProjectRow.id == project_id)
            .values(location=to_wkt_point(location))
        )

    def update_project_source_url(self, project_id: UUID, url: str) -> None:
        """Set a project's source_url; used when the developer moves its page."""
        self._session.execute(
            update(ProjectRow).where(ProjectRow.id == project_id).values(source_url=url)
        )

    def mark_projects_listed(
        self, developer_id: UUID, source_urls: Sequence[str], day: date
    ) -> None:
        """Set last_listed_on for the developer's projects with one of these source_urls."""
        self._session.execute(
            update(ProjectRow)
            .where(ProjectRow.developer_id == developer_id, ProjectRow.source_url.in_(source_urls))
            .values(last_listed_on=day)
        )

    def update_project_page(
        self,
        project_id: UUID,
        *,
        sale_status: SaleStatus,
        housing_class: HousingClass,
        whatsapp_number: str | None,
        listed_on: date,
    ) -> None:
        """Replace what the project's page says: sale status, VIS class and sales WhatsApp."""
        self._session.execute(
            update(ProjectRow)
            .where(ProjectRow.id == project_id)
            .values(
                sale_status=sale_status,
                housing_class=housing_class,
                whatsapp_number=whatsapp_number,
                last_listed_on=listed_on,
            )
        )

    def update_unit_type_sold_on(self, unit_type_id: UUID, sold_on: date | None) -> None:
        """Set the day a unit type was first seen sold; None when it is on sale again."""
        self._session.execute(
            update(UnitTypeRow).where(UnitTypeRow.id == unit_type_id).values(sold_on=sold_on)
        )

    def update_unit_type_rooms(
        self, unit_type_id: UUID, *, bedrooms: int | None, bathrooms: int | None
    ) -> None:
        """Set a unit type's room counts; the caller only fills the ones that were missing."""
        self._session.execute(
            update(UnitTypeRow)
            .where(UnitTypeRow.id == unit_type_id)
            .values(bedrooms=bedrooms, bathrooms=bathrooms)
        )

    def add_unit_type(self, unit_type: UnitType) -> None:
        """Insert a unit type; its name must be unique within the project."""
        self._session.add(
            UnitTypeRow(
                id=unit_type.id,
                project_id=unit_type.project_id,
                name=unit_type.name,
                private_area_m2=unit_type.private_area_m2,
                built_area_m2=unit_type.built_area_m2,
                bedrooms=unit_type.bedrooms,
                bathrooms=unit_type.bathrooms,
                sold_on=unit_type.sold_on,
            )
        )
        self._session.flush()

    def list_unit_types(self, project_id: UUID) -> list[UnitType]:
        """Return the project's unit types ordered by name."""
        rows = self._session.scalars(
            select(UnitTypeRow)
            .where(UnitTypeRow.project_id == project_id)
            .order_by(UnitTypeRow.name)
        )
        return [_to_unit_type(row) for row in rows]

    def replace_project_media(self, project_id: UUID, media: Sequence[ProjectMedia]) -> int:
        """Delete the project's media and insert these, in the session's transaction.

        Returns how many rows were deleted. The URLs are stored as given: the domain
        validated them, and the table's CHECKs refuse anything but https.

        Raises:
            sqlalchemy.exc.IntegrityError: if two items share a kind and URL or position, a
                floor plan has no unit type, or a unit type gets two plans or two tours.
        """
        # A DELETE returns a CursorResult, the only Result with rowcount.
        deleted: CursorResult[Any] = cast(
            CursorResult[Any],
            self._session.execute(
                delete(ProjectMediaRow).where(ProjectMediaRow.project_id == project_id)
            ),
        )
        self._session.add_all(
            ProjectMediaRow(
                id=uuid4(),
                project_id=project_id,
                kind=item.kind,
                unit_type_id=item.unit_type_id,
                url=item.url,
                position=item.position,
                thumb_url=item.thumb_url,
                width=item.width,
                thumb_width=item.thumb_width,
            )
            for item in media
        )
        self._session.flush()
        return deleted.rowcount
