"""SQLAlchemy implementation of ProjectPriceRepository (append-only)."""

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.pricing import ProjectPriceObservation
from sobreplano.infrastructure.db.models import ProjectPriceObservationRow


class SqlProjectPriceRepository:
    """Stores projects' own "from" prices in Postgres.

    There is no update or delete on purpose (constitution, principle 2); a database trigger
    enforces the same rule. Writes are never committed here.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, observation: ProjectPriceObservation) -> bool:
        """Insert the observation; False if the project already has one that day."""
        inserted = self._session.scalar(
            insert(ProjectPriceObservationRow)
            .values(
                id=observation.id,
                project_id=observation.project_id,
                price_cop=observation.price_cop,
                observed_at=observation.observed_at,
                observed_on=observation.observed_on,
                source_url=observation.source_url,
            )
            .on_conflict_do_nothing(index_elements=["project_id", "observed_on"])
            .returning(ProjectPriceObservationRow.id)
        )
        return inserted is not None
