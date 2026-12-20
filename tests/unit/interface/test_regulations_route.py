"""Contract of GET /regulations with an in-memory catalog: metadata only, never the text."""

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    PassageValidity,
)
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.api.dependencies import get_regulation_catalog
from sobreplano.interface.api.main import create_app
from sobreplano.interface.api.rate_limit import limit_list

CIRCULAR = LegalDocument(
    slug="circular-fonvivienda-0012-2024",
    kind=DocumentKind.CIRCULAR,
    title="Circular 0012 de 2024 de Fonvivienda",
    issuer="Fondo Nacional de Vivienda (Fonvivienda)",
    status=DocumentStatus.IN_FORCE,
    source_url="https://www.minvivienda.gov.co/sites/default/files/normativa/c.pdf",
    reviewed_on=date(2026, 12, 8),
    number="0012",
    issued_on=date(2024, 12, 16),
    review_by=date(2027, 3, 31),
)


class FakeCatalog:
    def list_documents(self) -> list[LegalDocument]:
        return [CIRCULAR]

    def list_validity(self) -> dict[str, list[PassageValidity]]:
        return {
            "circular-fonvivienda-0012-2024": [
                PassageValidity("Numeral 1", 1, date(2024, 12, 16)),
                PassageValidity(
                    "Numeral 2",
                    2,
                    date(2025, 1, 1),
                    amended_by="Circular X",
                    source_url="https://www.minvivienda.gov.co/x.pdf",
                ),
            ]
        }


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(Settings(database_url="postgresql+psycopg://unused@127.0.0.1:1/unused"))
    app.dependency_overrides[get_regulation_catalog] = FakeCatalog
    app.dependency_overrides[limit_list] = lambda: None
    with TestClient(app) as client:
        yield client


def test_regulations_lists_metadata_only(client: TestClient) -> None:
    response = client.get("/regulations")
    assert response.status_code == 200
    assert response.json() == [
        {
            "slug": "circular-fonvivienda-0012-2024",
            "kind": "circular",
            "title": "Circular 0012 de 2024 de Fonvivienda",
            "number": "0012",
            "issuer": "Fondo Nacional de Vivienda (Fonvivienda)",
            "issued_on": "2024-12-16",
            "status": "in_force",
            "source_url": "https://www.minvivienda.gov.co/sites/default/files/normativa/c.pdf",
            "reviewed_on": "2026-12-08",
            "review_by": "2027-03-31",
            "sources": [],
            "passages": [
                {
                    "heading": "Numeral 1",
                    "version": 1,
                    "valid_from": "2024-12-16",
                    "valid_to": None,
                    "amended_by": None,
                    "source_url": None,
                },
                {
                    "heading": "Numeral 2",
                    "version": 2,
                    "valid_from": "2025-01-01",
                    "valid_to": None,
                    "amended_by": "Circular X",
                    "source_url": "https://www.minvivienda.gov.co/x.pdf",
                },
            ],
        }
    ]


def test_regulations_is_under_the_list_rate_limit() -> None:
    def refuse() -> None:
        raise HTTPException(status_code=429)

    app = create_app(Settings(database_url="postgresql+psycopg://unused@127.0.0.1:1/unused"))
    app.dependency_overrides[get_regulation_catalog] = FakeCatalog
    app.dependency_overrides[limit_list] = refuse
    with TestClient(app) as client:
        assert client.get("/regulations").status_code == 429
