"""GET /regulations, the corpus documents without their text (SPEC 15a), and GET /minimum-wages."""

from fastapi import APIRouter

from sobreplano.interface.api.dependencies import RegulationCatalogDep
from sobreplano.interface.api.rate_limit import ListRateLimitDep
from sobreplano.interface.api.schemas import MinimumWageOut, RegulationDocumentOut

router = APIRouter(tags=["regulations"])


@router.get("/regulations")
def list_regulations(
    _rate_limit: ListRateLimitDep, catalog: RegulationCatalogDep
) -> list[RegulationDocumentOut]:
    """List the corpus documents, newest first: kind, status, dates and official link, the
    versions of the articles the advisor uses and a ficha's sources (for /normas/).

    The text is never listed; the advisor quotes it passage by passage.
    """
    validity = catalog.list_validity()
    return [
        RegulationDocumentOut.from_domain(document, validity.get(document.slug, ()))
        for document in catalog.list_documents()
    ]


@router.get("/minimum-wages")
def list_minimum_wages(
    _rate_limit: ListRateLimitDep, catalog: RegulationCatalogDep
) -> list[MinimumWageOut]:
    """List the loaded minimum wages, oldest year first, each with its decree and link.

    The site shows the profile's income brackets in pesos of the year with them (SPEC 15b).
    The Worker lets the edge keep the answer for a day.
    """
    return [MinimumWageOut.from_domain(wage) for wage in catalog.list_wages()]
