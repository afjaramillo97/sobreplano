"""The detector's replay over Postgres (SPEC 17b): prices, failed runs and statuses by day."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from factories import add_from_price, add_price, add_project, add_run, add_unit_type
from sqlalchemy import update
from sqlalchemy.orm import Session

from sobreplano.application.replay_changes import replay_changes
from sobreplano.domain.catalog import Developer
from sobreplano.domain.changes import ChangeKind
from sobreplano.domain.scraping import ScrapeRunStatus
from sobreplano.infrastructure.db.catalog_history_query import SqlCatalogHistoryQuery
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.models import ProjectRow
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)

pytestmark = pytest.mark.integration


def test_the_history_is_replayed_run_by_run(session: Session) -> None:
    catalog, prices = SqlCatalogRepository(session), SqlPriceObservationRepository(session)
    developer = Developer(uuid4(), "Ejemplo", f"dev-{uuid4().hex[:8]}", "https://example.com")
    catalog.add_developer(developer)
    project = add_project(catalog, developer, "Ejemplo")
    a = add_unit_type(catalog, project, "A")
    b = add_unit_type(catalog, project, "B", private_area_m2="70.00")
    created = datetime(2026, 10, 1, 12, tzinfo=UTC)
    session.execute(
        update(ProjectRow).where(ProjectRow.id == project.id).values(created_at=created)
    )
    for day in (1, 2, 4, 5, 6):
        add_run(session, developer, day)
    add_run(session, developer, 3, ScrapeRunStatus.FAILED)
    add_price(prices, a, 1, 300_000_000)
    add_price(prices, a, 2, 300_000_000)
    add_price(prices, a, 3, 290_000_000)  # its run failed: it does not count as one of the two
    add_price(prices, a, 4, 290_000_000)
    add_price(prices, a, 5, 290_000_000)
    add_price(prices, b, 2, 400_000_000)
    add_price(prices, b, 4, 400_000_000)
    add_from_price(session, project, 4, 290_000_000)
    catalog.update_unit_type_sold_on(b.id, date(2026, 10, 5))

    query = SqlCatalogHistoryQuery(session)
    histories = [h for h in query.histories() if h.listing.id == project.id]
    days = {developer.slug: query.run_days()[developer.slug]}
    assert days[developer.slug] == [date(2026, 10, d) for d in (1, 2, 4, 5, 6)]
    changes = replay_changes(histories, days).changes
    assert [(c.day.day, c.kind, c.unit) for c in changes] == [
        (4, ChangeKind.NEW_UNIT, "B"),
        (5, ChangeKind.PRICE_DOWN, "A"),
        (6, ChangeKind.UNIT_SOLD, "B"),
    ]
