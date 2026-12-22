"""SQLAlchemy implementation of ProjectListingQuery: filters, sort, price windows and status."""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Label,
    Row,
    Select,
    Subquery,
    and_,
    case,
    cast,
    false,
    func,
    null,
    nulls_last,
    or_,
    select,
    true,
    union,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import InstrumentedAttribute, Session

from sobreplano.domain.catalog import SaleStatus
from sobreplano.domain.listings import (
    ACCENTED,
    PLAIN,
    PUBLICATION_WINDOW_DAYS,
    DeveloperSummary,
    FromPrice,
    LatestPrice,
    PricePoint,
    ProjectDetail,
    ProjectFilters,
    ProjectListing,
    ProjectPage,
    ProjectSort,
    ProjectStatus,
    UnitTypeDetail,
    UnitTypeListing,
    is_withdrawn,
    normalize_name,
    unit_type_status,
)
from sobreplano.domain.media import MediaKind, ProjectMedia
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.db.geo import LAT, LON, to_geo_point
from sobreplano.infrastructure.db.models import (
    DeveloperRow,
    PriceObservationRow,
    ProjectMediaRow,
    ProjectPriceObservationRow,
    ProjectRow,
    ScrapeRunRow,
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

    At most 4 statements: count, page, unit types and media. A page that is not about housing
    is in no list; get_project still finds it, so the API can say it is gone.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage:
        """Return one page of projects plus the total that match, ignoring pagination.

        A project matches when one unit type meets every unit type filter at once, and the
        response carries only those unit types. With no current unit type, its own "from"
        price stands in for them (ProjectFilters) and it comes with no unit types. The unit
        types query is skipped when the page is empty.
        """
        by_price = sort == ProjectSort.PRICE
        has_unit_filters = _has_unit_type_filters(filters)

        listed = _listing_cutoffs()
        project_conditions = _project_conditions(filters, listed)
        count_query = (
            select(func.count())
            .select_from(ProjectRow)
            .join(DeveloperRow)
            .outerjoin(listed, listed.c.developer_id == ProjectRow.developer_id)
            .where(*project_conditions)
        )
        page_query = _projects(listed).where(*project_conditions)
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
            _with_media(_to_listing(found, unit_types[found[0].id]), media.get(found[0].id))
            for found in page
        ]
        return ProjectPage(items=items, total=total)

    def get_project(self, slug: str) -> ProjectDetail | None:
        """Return a project with the whole price history of each unit type, or None.

        Four statements: the project, its unit types with latest and first price, its
        media, and all the observations (the last is skipped without unit types).
        """
        found = self._session.execute(
            _projects(_listing_cutoffs()).where(ProjectRow.slug == slug)
        ).one_or_none()
        if found is None:
            return None
        project_id = found[0].id

        listing = _with_media(
            _to_listing(
                found,
                self._unit_types_by_project([project_id], ProjectFilters())[project_id],
            ),
            self._media_by_project([project_id]).get(project_id),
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
        """Return every developer and how many projects it has on sale, ordered by name.

        Sold out, withdrawn and not housing projects do not count.
        """
        listed = _listing_cutoffs()
        rows = self._session.execute(
            select(
                DeveloperRow.slug,
                DeveloperRow.name,
                DeveloperRow.website_url,
                func.count(ProjectRow.id),
            )
            .outerjoin(listed, listed.c.developer_id == DeveloperRow.id)
            .outerjoin(
                ProjectRow,
                and_(
                    ProjectRow.developer_id == DeveloperRow.id,
                    ProjectRow.sale_status != SaleStatus.NOT_HOUSING,
                    _on_the_market(listed),
                ),
            )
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
        """One row per project that meets the unit type filters, with min_price.

        min_price is the lowest current price among the unit types that meet them, else the
        project's current "from" price, else NULL. It is only computed when asked for, because
        it needs a scan of all observations.
        """
        if not (with_price or _has_price_filters(filters)):
            return (
                select(UnitTypeRow.project_id, cast(null(), BigInteger).label("min_price"))
                .where(*_unit_type_conditions(filters, None))
                .group_by(UnitTypeRow.project_id)
                .subquery()
            )
        latest = self._latest_prices(None)
        cutoffs = _publication_cutoffs()
        from_prices = _latest_from_prices()
        price = _current_price(latest, cutoffs)
        meets = and_(true(), UnitTypeRow.id.is_not(None), *_unit_type_conditions(filters, price))
        # What the "from" price cannot answer: bedrooms and area, on a unit type not sold.
        fits = and_(true(), UnitTypeRow.sold_on.is_(None), *_size_conditions(filters))
        per_project = (
            select(
                ProjectRow.id.label("project_id"),
                func.min(case((meets, price))).label("unit_price"),
                func.coalesce(func.bool_or(meets), false()).label("meets"),
                func.coalesce(func.bool_or(price.is_not(None)), false()).label("has_current"),
                func.coalesce(func.bool_or(fits), false()).label("fits"),
                func.min(_current_from_price(from_prices, cutoffs)).label("from_price"),
            )
            .select_from(ProjectRow)
            .outerjoin(UnitTypeRow, UnitTypeRow.project_id == ProjectRow.id)
            .outerjoin(latest, latest.c.unit_type_id == UnitTypeRow.id)
            .outerjoin(cutoffs, cutoffs.c.developer_id == ProjectRow.developer_id)
            .outerjoin(from_prices, from_prices.c.project_id == ProjectRow.id)
            .group_by(ProjectRow.id)
            .subquery()
        )
        by_from_price = and_(
            per_project.c.has_current.is_(False),
            per_project.c.from_price.is_not(None),
            *_price_conditions(filters, per_project.c.from_price),
            *([per_project.c.fits] if _size_conditions(filters) else []),
        )
        own_price = case((by_from_price, per_project.c.from_price))
        return (
            select(
                per_project.c.project_id,
                func.coalesce(per_project.c.unit_price, own_price).label("min_price"),
            )
            .where(or_(per_project.c.meets, by_from_price))
            .subquery()
        )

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
                    status=unit_type_status(latest_price, cutoff_on, sold=row.sold_on is not None),
                )
            )
        return result


def _publication_cutoffs() -> Subquery:
    """The publication cutoff of each developer with observations: developer_id, cutoff_on.

    Same rule as publication_cutoff: the oldest of the developer's PUBLICATION_WINDOW_DAYS
    latest distinct days with a price of any of its unit types or projects, from any source.
    """
    unit_days = (
        select(ProjectRow.developer_id, PriceObservationRow.observed_on.label("day"))
        .select_from(PriceObservationRow)
        .join(UnitTypeRow, UnitTypeRow.id == PriceObservationRow.unit_type_id)
        .join(ProjectRow, ProjectRow.id == UnitTypeRow.project_id)
    )
    project_days = (
        select(ProjectRow.developer_id, ProjectPriceObservationRow.observed_on.label("day"))
        .select_from(ProjectPriceObservationRow)
        .join(ProjectRow, ProjectRow.id == ProjectPriceObservationRow.project_id)
    )
    return _window_start(union(unit_days, project_days).subquery())


def _listing_cutoffs() -> Subquery:
    """The same window over the days of each developer's succeeded runs (see is_withdrawn)."""
    return _window_start(
        select(ScrapeRunRow.developer_id, ScrapeRunRow.run_on.label("day"))
        .where(ScrapeRunRow.status == ScrapeRunStatus.SUCCEEDED)
        .distinct()
        .subquery()
    )


def _window_start(days: Subquery) -> Subquery:
    """developer_id and cutoff_on, from one row per developer and distinct day."""
    ranked = select(
        days.c.developer_id,
        days.c.day,
        func.row_number()
        .over(partition_by=days.c.developer_id, order_by=days.c.day.desc())
        .label("day_rank"),
    ).subquery()
    return (
        select(ranked.c.developer_id, func.min(ranked.c.day).label("cutoff_on"))
        .where(ranked.c.day_rank <= PUBLICATION_WINDOW_DAYS)
        .group_by(ranked.c.developer_id)
        .subquery()
    )


def _latest_from_prices() -> Subquery:
    """The newest "from" price of each project: project_id, price_cop, observed_on."""
    row = ProjectPriceObservationRow
    return (
        select(row.project_id, row.price_cop, row.observed_on)
        .ext(distinct_on(row.project_id))
        .order_by(row.project_id, row.observed_on.desc())
        .subquery()
    )


def _current_from_price(from_prices: Subquery, cutoffs: Subquery) -> ColumnElement[int]:
    return case((from_prices.c.observed_on >= cutoffs.c.cutoff_on, from_prices.c.price_cop))


def _on_the_market(listed: Subquery) -> ColumnElement[bool]:
    """Neither sold out nor withdrawn (OFF_THE_MARKET); without a listing day, not withdrawn."""
    return and_(
        ProjectRow.sale_status != SaleStatus.SOLD_OUT,
        func.coalesce(ProjectRow.last_listed_on >= listed.c.cutoff_on, true()),
    )


def _projects(
    listed: Subquery,
) -> Select[ProjectRow, str, str, float, float, Any, Any, Any, Any]:
    """Projects with what _to_listing needs, in its order; one statement."""
    cutoffs = _publication_cutoffs()
    from_prices = _latest_from_prices()
    return (
        select(
            ProjectRow,
            DeveloperRow.name,
            DeveloperRow.slug,
            LAT,
            LON,
            listed.c.cutoff_on,
            from_prices.c.price_cop,
            from_prices.c.observed_on,
            cutoffs.c.cutoff_on,
        )
        .select_from(ProjectRow)
        .join(DeveloperRow)
        .outerjoin(listed, listed.c.developer_id == ProjectRow.developer_id)
        .outerjoin(cutoffs, cutoffs.c.developer_id == ProjectRow.developer_id)
        .outerjoin(from_prices, from_prices.c.project_id == ProjectRow.id)
    )


def _current_price(latest: Subquery, cutoffs: Subquery) -> ColumnElement[int]:
    """The latest price of a current unit type, NULL otherwise (see unit_type_status).

    A unit type with a price always has a cutoff: its developer has observations.
    """
    current = and_(latest.c.observed_on >= cutoffs.c.cutoff_on, UnitTypeRow.sold_on.is_(None))
    return case((current, latest.c.price_cop))


def _to_listing(
    found: Row[ProjectRow, str, str, float, float, Any, Any, Any, Any],
    unit_types: list[UnitTypeListing],
) -> ProjectListing:
    """A ProjectListing from a row of _projects and its unit types."""
    row, developer_name, developer_slug, lat, lon, listing_cutoff, *own_price = found
    from_price_cop, from_price_on, publication_cutoff = own_price
    from_price = None
    if from_price_cop is not None:
        current = publication_cutoff is None or from_price_on >= publication_cutoff
        from_price = FromPrice(from_price_cop, from_price_on, current)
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
        sale_status=row.sale_status,
        housing_class=row.housing_class,
        from_price=from_price,
        withdrawn=is_withdrawn(row.last_listed_on, listing_cutoff),
        whatsapp_number=row.whatsapp_number,
    )


def _with_media(listing: ProjectListing, media: _Media | None) -> ProjectListing:
    """The listing with its media, or none for a project the developer no longer publishes.

    A not_published project (SPEC 13) or a withdrawn one shows no media: the developer took
    its page down and the image URLs usually break with it. A sold out one still has a page.
    """
    if media is None or listing.status in (ProjectStatus.NOT_PUBLISHED, ProjectStatus.WITHDRAWN):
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
    if current_price is None:
        return _size_conditions(filters)
    conditions = [*_size_conditions(filters), *_price_conditions(filters, current_price)]
    if filters.current_only:
        conditions.append(current_price.is_not(None))
    return conditions


def _price_conditions(
    filters: ProjectFilters, price: ColumnElement[int]
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if filters.min_price is not None:
        conditions.append(price >= filters.min_price)
    if filters.max_price is not None:
        conditions.append(price <= filters.max_price)
    return conditions


def _size_conditions(filters: ProjectFilters) -> list[ColumnElement[bool]]:
    base_area = func.coalesce(UnitTypeRow.private_area_m2, UnitTypeRow.built_area_m2)
    conditions: list[ColumnElement[bool]] = []
    if filters.min_bedrooms is not None:
        conditions.append(UnitTypeRow.bedrooms >= filters.min_bedrooms)
    if filters.min_area is not None:
        conditions.append(base_area >= filters.min_area)
    if filters.max_area is not None:
        conditions.append(base_area <= filters.max_area)
    return conditions


def _project_conditions(filters: ProjectFilters, listed: Subquery) -> list[ColumnElement[bool]]:
    """WHERE clauses for the project level filters: municipality, developer slug and name.

    Never a project that is not housing; with current_only, only those on the market.
    """
    conditions: list[ColumnElement[bool]] = [ProjectRow.sale_status != SaleStatus.NOT_HOUSING]
    if filters.current_only:
        conditions.append(_on_the_market(listed))
    if filters.name is not None:
        # translate() instead of the unaccent extension: no migration, same pairs as Python.
        plain_name = func.translate(func.lower(ProjectRow.name), ACCENTED, PLAIN)
        conditions.append(plain_name.contains(normalize_name(filters.name), autoescape=True))
    if filters.municipality is not None:
        conditions.append(ProjectRow.municipality == filters.municipality)
    if filters.developer is not None:
        conditions.append(DeveloperRow.slug == filters.developer)
    return conditions
