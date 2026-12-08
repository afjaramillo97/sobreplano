"""SQLAlchemy implementation of ProjectListingQuery: filters, sort, price windows and status."""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Label,
    Subquery,
    case,
    cast,
    func,
    null,
    nulls_last,
    select,
)
from sqlalchemy.orm import InstrumentedAttribute, Session

from sobreplano.domain.listings import (
    ACCENTED,
    PLAIN,
    PUBLICATION_WINDOW_DAYS,
    DeveloperSummary,
    LatestPrice,
    PricePoint,
    ProjectDetail,
    ProjectFilters,
    ProjectListing,
    ProjectPage,
    ProjectSort,
    PublicationStatus,
    UnitTypeDetail,
    UnitTypeListing,
    normalize_name,
    unit_type_status,
)
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.infrastructure.db.geo import LAT, LON, to_geo_point
from sobreplano.infrastructure.db.models import (
    DeveloperRow,
    PriceObservationRow,
    ProjectMediaRow,
    ProjectRow,
    UnitTypeRow,
)

# Project media order in the API: images (cover first), then tours, then videos.
_KIND_ORDER = {MediaKind.IMAGE: 0, MediaKind.TOUR: 1, MediaKind.VIDEO: 2}


@dataclass
class _Media:
    """One project's media rows, split into the project's own and its unit types'."""

    project: list[ProjectMedia] = field(default_factory=list[ProjectMedia])
    floor_plans: dict[UUID, ProjectMedia] = field(default_factory=dict[UUID, ProjectMedia])
    tours: dict[UUID, str] = field(default_factory=dict[UUID, str])


class SqlProjectListingQuery:
    """Lists projects with the latest and first price of each unit type, and their media.

    At most 4 statements: count, page, unit types and media.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage:
        """Return one page of projects plus the total that match, ignoring pagination.

        A project matches when one unit type meets every unit type filter at once, and the
        response carries only those unit types. The unit types query is skipped when the page
        is empty.
        """
        by_price = sort == ProjectSort.PRICE
        has_unit_filters = _has_unit_type_filters(filters)

        project_conditions = _project_conditions(filters)
        count_query = (
            select(func.count())
            .select_from(ProjectRow)
            .join(DeveloperRow)
            .where(*project_conditions)
        )
        page_query = (
            select(ProjectRow, DeveloperRow.name, DeveloperRow.slug, LAT, LON)
            .join(DeveloperRow)
            .where(*project_conditions)
        )
        if has_unit_filters:
            counted = self._matching_projects(filters, with_price=False)
            count_query = count_query.join(counted, counted.c.project_id == ProjectRow.id)
        if by_price or has_unit_filters:
            matching = self._matching_projects(filters, with_price=by_price)
            # Inner join: only projects with a matching unit type. Outer join when sorting
            # without unit type filters, so projects without unit types or prices go last.
            page_query = (
                page_query.join(matching, matching.c.project_id == ProjectRow.id)
                if has_unit_filters
                else page_query.outerjoin(matching, matching.c.project_id == ProjectRow.id)
            )
            if by_price:
                page_query = page_query.order_by(nulls_last(matching.c.min_price.asc()))
        page_query = page_query.order_by(ProjectRow.name, ProjectRow.id).limit(limit).offset(offset)

        total = self._session.scalar(count_query) or 0
        page = self._session.execute(page_query).all()
        if not page:
            return ProjectPage(items=[], total=total)

        project_ids = [row.id for row, *_ in page]
        unit_types = self._unit_types_by_project(project_ids, filters)
        media = self._media_by_project(project_ids)
        items = [
            _with_media(
                _to_listing(row, developer_name, developer_slug, lat, lon, unit_types[row.id]),
                media.get(row.id),
            )
            for row, developer_name, developer_slug, lat, lon in page
        ]
        return ProjectPage(items=items, total=total)

    def get_project(self, slug: str) -> ProjectDetail | None:
        """Return a project with the whole price history of each unit type, or None.

        Four statements: the project, its unit types with latest and first price, its
        media, and all the observations (the last is skipped without unit types).
        """
        found = self._session.execute(
            select(ProjectRow, DeveloperRow.name, DeveloperRow.slug, LAT, LON)
            .join(DeveloperRow)
            .where(ProjectRow.slug == slug)
        ).one_or_none()
        if found is None:
            return None
        row, developer_name, developer_slug, lat, lon = found

        listing = _with_media(
            _to_listing(
                row,
                developer_name,
                developer_slug,
                lat,
                lon,
                self._unit_types_by_project([row.id], ProjectFilters())[row.id],
            ),
            self._media_by_project([row.id]).get(row.id),
        )
        unit_types = listing.unit_types
        history: dict[UUID, list[PricePoint]] = defaultdict(list)
        if unit_types:
            observations = self._session.execute(
                select(
                    PriceObservationRow.unit_type_id,
                    PriceObservationRow.observed_on,
                    PriceObservationRow.price_cop,
                    PriceObservationRow.source,
                )
                .where(PriceObservationRow.unit_type_id.in_([unit.id for unit in unit_types]))
                .order_by(PriceObservationRow.observed_on)
            )
            for unit_type_id, observed_on, price_cop, source in observations:
                history[unit_type_id].append(PricePoint(observed_on, price_cop, source))

        return ProjectDetail(
            project=listing,
            unit_types=[UnitTypeDetail(unit, history[unit.id]) for unit in unit_types],
        )

    def list_developers(self) -> list[DeveloperSummary]:
        """Return every developer with its number of projects, ordered by name, in one statement."""
        rows = self._session.execute(
            select(
                DeveloperRow.slug,
                DeveloperRow.name,
                DeveloperRow.website_url,
                func.count(ProjectRow.id),
            )
            .outerjoin(ProjectRow, ProjectRow.developer_id == DeveloperRow.id)
            .group_by(DeveloperRow.id)
            .order_by(DeveloperRow.name, DeveloperRow.id)
        )
        return [
            DeveloperSummary(slug=slug, name=name, website_url=website_url, projects=projects)
            for slug, name, website_url, projects in rows
        ]

    def _media_by_project(self, project_ids: list[UUID]) -> dict[UUID, _Media]:
        """Media of the given projects, in one statement, skipping media_allowed = false."""
        rows = self._session.scalars(
            select(ProjectMediaRow)
            .join(ProjectRow, ProjectRow.id == ProjectMediaRow.project_id)
            .join(DeveloperRow, DeveloperRow.id == ProjectRow.developer_id)
            .where(ProjectMediaRow.project_id.in_(project_ids))
            .where(DeveloperRow.media_allowed)
            .order_by(ProjectMediaRow.position)
        )
        result: dict[UUID, _Media] = defaultdict(_Media)
        for row in rows:
            item = ProjectMedia(
                kind=row.kind,
                url=row.url,
                position=row.position,
                unit_type_id=row.unit_type_id,
                thumb_url=row.thumb_url,
                width=row.width,
                thumb_width=row.thumb_width,
            )
            media = result[row.project_id]
            if row.unit_type_id is None:
                media.project.append(item)
            elif row.kind is MediaKind.FLOOR_PLAN:
                media.floor_plans[row.unit_type_id] = item
            else:
                media.tours[row.unit_type_id] = row.url
        for media in result.values():
            media.project.sort(
                key=lambda m: (_KIND_ORDER.get(m.kind, len(_KIND_ORDER)), m.position)
            )
        return result

    @staticmethod
    def _latest_prices(project_ids: list[UUID] | None) -> Subquery:
        """Newest and oldest observation of each unit type, one row per unit type.

        With project_ids, only the unit types of those projects enter the window, so the scan
        does not grow with the catalog; None scans every observation (price filters and sort).
        """
        unit_type_id = PriceObservationRow.unit_type_id

        def first_of(column: InstrumentedAttribute[Any], label: str) -> Label[Any]:
            # Without a frame, the default one starts at the partition's first row, so this is
            # always the oldest observation. type_ keeps the enum conversion of `source`.
            return (
                func.first_value(column, type_=column.type)
                .over(partition_by=unit_type_id, order_by=PriceObservationRow.observed_on)
                .label(label)
            )

        ranked = select(
            PriceObservationRow.unit_type_id,
            PriceObservationRow.price_cop,
            PriceObservationRow.observed_on,
            PriceObservationRow.source,
            func.row_number()
            .over(partition_by=unit_type_id, order_by=PriceObservationRow.observed_on.desc())
            .label("rank"),
            first_of(PriceObservationRow.price_cop, "first_price_cop"),
            first_of(PriceObservationRow.observed_on, "first_on"),
            first_of(PriceObservationRow.source, "first_source"),
        )
        if project_ids is not None:
            ranked = ranked.where(
                PriceObservationRow.unit_type_id.in_(
                    select(UnitTypeRow.id).where(UnitTypeRow.project_id.in_(project_ids))
                )
            )
        ranked_sq = ranked.subquery()
        return (
            select(
                ranked_sq.c.unit_type_id,
                ranked_sq.c.price_cop,
                ranked_sq.c.observed_on,
                ranked_sq.c.source,
                ranked_sq.c.first_price_cop,
                ranked_sq.c.first_on,
                ranked_sq.c.first_source,
            )
            .where(ranked_sq.c.rank == 1)
            .subquery()
        )

    def _matching_projects(self, filters: ProjectFilters, *, with_price: bool) -> Subquery:
        """One row per project that has a unit type meeting the filters, with min_price.

        min_price is the lowest current price among those unit types (NULL if none is
        current); it is only computed when asked for, because it needs a scan of all
        observations.
        """
        query = select(UnitTypeRow.project_id)
        if with_price or _has_price_filters(filters):
            latest = self._latest_prices(None)
            cutoffs = _publication_cutoffs()
            query = (
                query.join(ProjectRow, ProjectRow.id == UnitTypeRow.project_id)
                .outerjoin(latest, latest.c.unit_type_id == UnitTypeRow.id)
                .outerjoin(cutoffs, cutoffs.c.developer_id == ProjectRow.developer_id)
            )
            price = _current_price(latest, cutoffs)
            conditions = _unit_type_conditions(filters, price)
            query = query.add_columns(func.min(price).label("min_price"))
        else:
            conditions = _unit_type_conditions(filters, None)
            query = query.add_columns(cast(null(), BigInteger).label("min_price"))
        return query.where(*conditions).group_by(UnitTypeRow.project_id).subquery()

    def _unit_types_by_project(
        self, project_ids: list[UUID], filters: ProjectFilters
    ) -> dict[UUID, list[UnitTypeListing]]:
        """Unit types of the given projects that meet the filters, with prices and status."""
        latest = self._latest_prices(project_ids)
        cutoffs = _publication_cutoffs()
        rows = self._session.execute(
            select(
                UnitTypeRow,
                latest.c.price_cop,
                latest.c.observed_on,
                latest.c.source,
                latest.c.first_price_cop,
                latest.c.first_on,
                latest.c.first_source,
                cutoffs.c.cutoff_on,
            )
            .join(ProjectRow, ProjectRow.id == UnitTypeRow.project_id)
            .outerjoin(latest, latest.c.unit_type_id == UnitTypeRow.id)
            .outerjoin(cutoffs, cutoffs.c.developer_id == ProjectRow.developer_id)
            .where(UnitTypeRow.project_id.in_(project_ids))
            .where(*_unit_type_conditions(filters, _current_price(latest, cutoffs)))
            .order_by(UnitTypeRow.name)
        )
        result: dict[UUID, list[UnitTypeListing]] = defaultdict(list)
        for (
            row,
            price_cop,
            observed_on,
            source,
            first_cop,
            first_on,
            first_source,
            cutoff_on,
        ) in rows:
            latest_price = (
                None
                if price_cop is None
                else LatestPrice(price_cop=price_cop, observed_on=observed_on, source=source)
            )
            result[row.project_id].append(
                UnitTypeListing(
                    id=row.id,
                    name=row.name,
                    private_area_m2=row.private_area_m2,
                    built_area_m2=row.built_area_m2,
                    bedrooms=row.bedrooms,
                    bathrooms=row.bathrooms,
                    latest_price=latest_price,
                    first_price=(
                        None
                        if first_cop is None
                        else PricePoint(
                            observed_on=first_on, price_cop=first_cop, source=first_source
                        )
                    ),
                    status=unit_type_status(latest_price, cutoff_on),
                )
            )
        return result


def _publication_cutoffs() -> Subquery:
    """The publication cutoff of each developer with observations: developer_id, cutoff_on.

    Same rule as publication_cutoff: the oldest of the developer's PUBLICATION_WINDOW_DAYS
    latest distinct days with an observation of any of its projects, from any source.
    """
    days = (
        select(
            ProjectRow.developer_id,
            PriceObservationRow.observed_on,
            func.dense_rank()
            .over(
                partition_by=ProjectRow.developer_id,
                order_by=PriceObservationRow.observed_on.desc(),
            )
            .label("day_rank"),
        )
        .select_from(PriceObservationRow)
        .join(UnitTypeRow, UnitTypeRow.id == PriceObservationRow.unit_type_id)
        .join(ProjectRow, ProjectRow.id == UnitTypeRow.project_id)
        .group_by(ProjectRow.developer_id, PriceObservationRow.observed_on)
        .subquery()
    )
    return (
        select(days.c.developer_id, func.min(days.c.observed_on).label("cutoff_on"))
        .where(days.c.day_rank <= PUBLICATION_WINDOW_DAYS)
        .group_by(days.c.developer_id)
        .subquery()
    )


def _current_price(latest: Subquery, cutoffs: Subquery) -> ColumnElement[int]:
    """The latest price of a current unit type, NULL otherwise (see unit_type_status).

    A unit type with a price always has a cutoff: its developer has observations.
    """
    return case((latest.c.observed_on >= cutoffs.c.cutoff_on, latest.c.price_cop))


def _to_listing(
    row: ProjectRow,
    developer_name: str,
    developer_slug: str,
    lat: float | None,
    lon: float | None,
    unit_types: list[UnitTypeListing],
) -> ProjectListing:
    """A ProjectListing from a project row, its developer and the point read with LAT and LON."""
    return ProjectListing(
        id=row.id,
        slug=row.slug,
        name=row.name,
        developer_name=developer_name,
        developer_slug=developer_slug,
        municipality=row.municipality,
        neighborhood=row.neighborhood,
        location=to_geo_point(lat, lon),
        source_url=row.source_url,
        unit_types=unit_types,
    )


def _with_media(listing: ProjectListing, media: _Media | None) -> ProjectListing:
    """The listing with its media, or none for a project the developer no longer publishes.

    A not_published project (SPEC 13) shows no media: the developer took its page down
    and the image URLs usually break with it.
    """
    if media is None or listing.status is PublicationStatus.NOT_PUBLISHED:
        return listing
    unit_types = [
        replace(
            unit_type,
            floor_plan=media.floor_plans.get(unit_type.id),
            tour_url=media.tours.get(unit_type.id),
        )
        for unit_type in listing.unit_types
    ]
    return replace(listing, unit_types=unit_types, media=tuple(media.project))


def _has_unit_type_filters(filters: ProjectFilters) -> bool:
    """True if any filter applies to a unit type rather than to the project."""
    return _has_price_filters(filters) or any(
        value is not None for value in (filters.min_bedrooms, filters.min_area, filters.max_area)
    )


def _has_price_filters(filters: ProjectFilters) -> bool:
    """True if a filter needs each unit type's current price (and so the observations)."""
    return filters.current_only or filters.min_price is not None or filters.max_price is not None


def _unit_type_conditions(
    filters: ProjectFilters, current_price: ColumnElement[int] | None
) -> list[ColumnElement[bool]]:
    """WHERE clauses for the unit type filters; a NULL value never meets a filter on it.

    Price filters and current_only apply to current_price (see _current_price), so a unit
    type the developer no longer publishes never meets them. The area is the base area of
    price_per_m2_cop: private if known, else built.
    """
    base_area = func.coalesce(UnitTypeRow.private_area_m2, UnitTypeRow.built_area_m2)
    conditions: list[ColumnElement[bool]] = []
    if filters.min_bedrooms is not None:
        conditions.append(UnitTypeRow.bedrooms >= filters.min_bedrooms)
    if filters.min_area is not None:
        conditions.append(base_area >= filters.min_area)
    if filters.max_area is not None:
        conditions.append(base_area <= filters.max_area)
    if current_price is not None:
        if filters.current_only:
            conditions.append(current_price.is_not(None))
        if filters.min_price is not None:
            conditions.append(current_price >= filters.min_price)
        if filters.max_price is not None:
            conditions.append(current_price <= filters.max_price)
    return conditions


def _project_conditions(filters: ProjectFilters) -> list[ColumnElement[bool]]:
    """WHERE clauses for the project level filters: municipality, developer slug and name."""
    conditions: list[ColumnElement[bool]] = []
    if filters.name is not None:
        # translate() instead of the unaccent extension: no migration, same pairs as Python.
        plain_name = func.translate(func.lower(ProjectRow.name), ACCENTED, PLAIN)
        conditions.append(plain_name.contains(normalize_name(filters.name), autoescape=True))
    if filters.municipality is not None:
        conditions.append(ProjectRow.municipality == filters.municipality)
    if filters.developer is not None:
        conditions.append(DeveloperRow.slug == filters.developer)
    return conditions
