"""Integration tests for the caja subsidy brackets: stored, updated, removed and read by day."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from sobreplano.domain.subsidy import IncomeBracket, SubsidyBracket, bracket_key
from sobreplano.infrastructure.db.models import SubsidyBracketRow
from sobreplano.infrastructure.db.regulation_repository import SqlRegulationCorpusRepository
from sobreplano.infrastructure.db.regulation_search import SqlRegulationCatalog

pytestmark = pytest.mark.integration

UP_TO_2 = SubsidyBracket(
    bracket=IncomeBracket.UP_TO_2,
    min_income_smmlv=Decimal(0),
    max_income_smmlv=Decimal(2),
    max_subsidy_smmlv=Decimal(30),
    max_price_share_pct=Decimal(90),
    document_slug="decreto-1077-2015",
    heading="Artículo 2.1.1.1.1.1.8, numeral 2",
    valid_from=date(2019, 8, 26),
)
OVER_2 = replace(
    UP_TO_2,
    bracket=IncomeBracket.OVER_2_UP_TO_4,
    min_income_smmlv=Decimal(2),
    max_income_smmlv=Decimal(4),
    max_subsidy_smmlv=Decimal(20),
)


@pytest.fixture
def repository(session: Session) -> SqlRegulationCorpusRepository:
    # The local database may hold the real brackets; the test's transaction is rolled back.
    session.execute(delete(SubsidyBracketRow))
    return SqlRegulationCorpusRepository(session)


def test_brackets_round_trip(repository: SqlRegulationCorpusRepository) -> None:
    repository.save_bracket(OVER_2)
    repository.save_bracket(UP_TO_2)
    assert repository.stored_brackets() == {
        bracket_key(UP_TO_2): UP_TO_2,
        bracket_key(OVER_2): OVER_2,
    }


def test_saving_again_updates_by_key(repository: SqlRegulationCorpusRepository) -> None:
    repository.save_bracket(UP_TO_2)
    repository.save_bracket(replace(UP_TO_2, max_subsidy_smmlv=Decimal(25)))
    assert repository.stored_brackets()[bracket_key(UP_TO_2)].max_subsidy_smmlv == 25


def test_delete_bracket(repository: SqlRegulationCorpusRepository) -> None:
    repository.save_bracket(UP_TO_2)
    repository.delete_bracket(bracket_key(UP_TO_2))
    assert repository.stored_brackets() == {}


def test_brackets_on_a_day_lowest_first(
    session: Session, repository: SqlRegulationCorpusRepository
) -> None:
    repository.save_bracket(OVER_2)
    repository.save_bracket(replace(UP_TO_2, valid_to=date(2026, 1, 1)))
    repository.save_bracket(
        replace(UP_TO_2, valid_from=date(2026, 1, 1), max_subsidy_smmlv=Decimal(35))
    )
    catalog = SqlRegulationCatalog(session)
    before, after = catalog.brackets_on(date(2025, 6, 1)), catalog.brackets_on(date(2026, 6, 1))
    assert [(b.bracket, b.max_subsidy_smmlv) for b in before] == [
        ("up_to_2", 30),
        ("over_2_up_to_4", 20),
    ]
    assert [(b.bracket, b.max_subsidy_smmlv) for b in after] == [
        ("up_to_2", 35),
        ("over_2_up_to_4", 20),
    ]
    assert catalog.brackets_on(date(2019, 8, 25)) == []
