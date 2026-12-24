"""What an account may save and ask to be told (SPEC 17b)."""

from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from sobreplano.domain.alerts import (
    AlertPreferences,
    NewsTopic,
    Review,
    SavedSearch,
    StoredChange,
)
from sobreplano.domain.changes import Change, ChangeKind, HoldReason
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.search import SearchCriteria

FOUND = datetime(2026, 12, 24, 12, tzinfo=UTC)
DECIDED = datetime(2026, 12, 26, 12, tzinfo=UTC)


@pytest.mark.parametrize("name", ["", " VIS", "x" * 61, "VIS\u202een Bello"])
def test_a_search_needs_a_plain_name(name: str) -> None:
    with pytest.raises(DomainValidationError):
        SavedSearch(uuid4(), uuid4(), name, SearchCriteria(vis=True))


def test_a_search_needs_a_filter() -> None:
    with pytest.raises(DomainValidationError):
        SavedSearch(uuid4(), uuid4(), "Todo", SearchCriteria())


def test_news_are_off_until_asked_for() -> None:
    assert not any(AlertPreferences().wants(topic) for topic in NewsTopic)
    assert AlertPreferences(wage=True).wants(NewsTopic.WAGE)


def test_a_held_change_is_available_from_its_release() -> None:
    change = Change(uuid4(), "p", "P", "capital", date(2026, 12, 24), ChangeKind.WITHDRAWN)
    stored = StoredChange(uuid4(), change, FOUND)
    assert stored.available_at == FOUND
    held = replace(stored, change=replace(change, held=HoldReason.MANY_LEAVING))
    assert held.available_at is None
    assert replace(held, review=Review.DISCARDED, reviewed_at=DECIDED).available_at is None
    assert replace(held, review=Review.RELEASED, reviewed_at=DECIDED).available_at == DECIDED
