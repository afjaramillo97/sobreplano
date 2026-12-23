"""Account rules: the name, how recent a sign-in is, and the advisor's reserved budget."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from sobreplano.domain.accounts import (
    Account,
    Identity,
    advisor_allowance,
    normalize_display_name,
)
from sobreplano.domain.errors import DomainValidationError

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("  Ana   María ", "Ana María"),
        ("Jose\u0301", "José"),
        ("Ñ", "Ñ"),
        ("a" * 40, "a" * 40),
        ("Ana\nMaría", "Ana María"),
    ],
)
def test_the_name_is_stored_normalized(typed: str, stored: str) -> None:
    assert normalize_display_name(typed) == stored


@pytest.mark.parametrize("typed", ["", "   ", "a" * 41, "Ana\x00", "Ana\u202egro", "a\u200bb"])
def test_a_bad_name_is_refused(typed: str) -> None:
    with pytest.raises(DomainValidationError):
        normalize_display_name(typed)


def test_an_account_needs_its_name_normalized() -> None:
    with pytest.raises(DomainValidationError):
        Account(uuid4(), " Ana ", NOW, NOW)


@pytest.mark.parametrize(
    ("ago", "recent"),
    [
        (timedelta(0), True),
        (timedelta(minutes=15), True),
        (timedelta(minutes=15, seconds=1), False),
    ],
)
def test_a_sign_in_is_recent_for_fifteen_minutes(ago: timedelta, recent: bool) -> None:
    assert Identity(uuid4(), None, NOW - ago).signed_in_recently(NOW) is recent


def test_a_token_that_does_not_say_when_is_not_recent() -> None:
    assert not Identity(uuid4(), None, None).signed_in_recently(NOW)


@pytest.mark.parametrize(
    ("has_account", "enabled", "budget"),
    [(False, True, "0.12"), (True, True, "0.20"), (False, False, "0.20"), (True, False, "0.20")],
)
def test_the_reserve_only_stops_people_without_an_account(
    has_account: bool, enabled: bool, budget: str
) -> None:
    allowance = advisor_allowance(
        has_account=has_account,
        accounts_enabled=enabled,
        total_usd=Decimal("0.20"),
        anonymous_usd=Decimal("0.12"),
    )
    assert allowance.budget_usd == Decimal(budget)


def test_a_total_below_the_anonymous_share_still_caps_everyone() -> None:
    allowance = advisor_allowance(
        has_account=False,
        accounts_enabled=True,
        total_usd=Decimal("0.05"),
        anonymous_usd=Decimal("0.12"),
    )
    assert allowance.budget_usd == Decimal("0.05")
