"""GET /regulations: the documents of the regulations corpus, without their text (SPEC 15a)."""

from fastapi import APIRouter

from sobreplano.interface.api.dependencies import RegulationCatalogDep
from sobreplano.interface.api.rate_limit import ListRateLimitDep
from sobreplano.interface.api.schemas import RegulationDocumentOut

router = APIRouter(tags=["regulations"])


@router.get("/regulations")
def list_regulations(
    _rate_limit: ListRateLimitDep, catalog: RegulationCatalogDep
) -> list[RegulationDocumentOut]:
    """List the corpus documents, newest first: kind, status, dates and official link.

    The text is never listed; the advisor quotes it passage by passage.
    """
    return [RegulationDocumentOut.from_domain(document) for document in catalog.list_documents()]
