"""GET /projects and GET /projects/{slug}: search with filters, and one project with history."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from sobreplano.domain.catalog import Municipality, SaleStatus
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.listings import ProjectFilters, ProjectSort
from sobreplano.interface.api.dependencies import ListingQueryDep
from sobreplano.interface.api.rate_limit import DetailRateLimitDep, ListRateLimitDep
from sobreplano.interface.api.schemas import ProjectDetailOut, ProjectListResponse

router = APIRouter(tags=["projects"])

# Small pages and a bounded offset: walking the whole catalog takes many requests (SPEC 10).
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
MAX_OFFSET = 1000


@router.get("/projects")
def list_projects(
    _rate_limit: ListRateLimitDep,
    listing_query: ListingQueryDep,
    municipality: Annotated[Municipality | None, Query()] = None,
    developer: Annotated[str | None, Query(description="Developer slug; unknown gives []")] = None,
    min_price: Annotated[int | None, Query(gt=0, description="COP, current price")] = None,
    max_price: Annotated[int | None, Query(gt=0, description="COP, current price")] = None,
    min_bedrooms: Annotated[int | None, Query(gt=0)] = None,
    min_area: Annotated[Decimal | None, Query(gt=0, description="m², private else built")] = None,
    max_area: Annotated[Decimal | None, Query(gt=0, description="m², private else built")] = None,
    current_only: Annotated[
        bool, Query(description="Only projects on sale and unit types still published")
    ] = False,
    sort: Annotated[ProjectSort, Query()] = ProjectSort.NAME,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> ProjectListResponse:
    """Search projects; one unit type must meet every price, bedroom and area filter at once.

    Each project carries only the unit types that meet them. Price filters and sort=price
    only count current unit types; current_only also drops the rest, and the projects sold
    out or withdrawn. A project with no current unit type counts by its current from_price
    and then carries no unit types. By default every project is listed: the site builds a
    page for each.
    A bad value, an unknown municipality, or a minimum above its maximum gives 422.
    """
    try:
        filters = ProjectFilters(
            municipality=municipality,
            developer=developer,
            min_price=min_price,
            max_price=max_price,
            min_bedrooms=min_bedrooms,
            min_area=min_area,
            max_area=max_area,
            current_only=current_only,
        )
    except DomainValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    page = listing_query.list_projects(filters=filters, sort=sort, limit=limit, offset=offset)
    return ProjectListResponse.from_domain(page, limit=limit, offset=offset)


@router.get("/projects/{slug}")
def get_project(
    _rate_limit: DetailRateLimitDep,
    listing_query: ListingQueryDep,
    slug: Annotated[str, Path(pattern="^[a-z0-9-]{1,80}$")],
) -> ProjectDetailOut:
    """Return a project with all its unit types and their price history.

    404 if unknown; 410 if its page turned out not to be about housing.
    """
    detail = listing_query.get_project(slug)
    if detail is None:
        raise HTTPException(status_code=404, detail="project not found")
    if detail.project.sale_status is SaleStatus.NOT_HOUSING:
        raise HTTPException(status_code=410, detail="not a housing project")
    return ProjectDetailOut.from_domain(detail)
