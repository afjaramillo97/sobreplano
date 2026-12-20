"""Unit tests for the caja subsidy brackets, locating an income and the profile's text."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.subsidy import (
    CajaOption,
    IncomeBracket,
    SubsidyBracket,
    SubsidyProfile,
    locate_income,
    profile_context,
    scrub_profile_codes,
)

WAGE_2026 = 1_750_905


def _bracket(bracket: IncomeBracket, low: int, high: int, subsidy: int) -> SubsidyBracket:
    return SubsidyBracket(
        bracket=bracket,
        min_income_smmlv=Decimal(low),
        max_income_smmlv=Decimal(high),
        max_subsidy_smmlv=Decimal(subsidy),
        max_price_share_pct=Decimal(90),
        document_slug="decreto-1077-2015",
        heading="Artículo 2.1.1.1.1.1.9",
        valid_from=date(2019, 8, 26),
    )


BRACKETS = [
    _bracket(IncomeBracket.UP_TO_2, 0, 2, 30),
    _bracket(IncomeBracket.OVER_2_UP_TO_4, 2, 4, 20),
]


@pytest.mark.parametrize(
    ("income", "expected"),
    [
        (3_000_000, IncomeBracket.UP_TO_2),
        (3_501_810, IncomeBracket.UP_TO_2),  # exactly 2 SMMLV: "hasta 2" includes it
        (3_501_811, IncomeBracket.OVER_2_UP_TO_4),
        (7_003_620, IncomeBracket.OVER_2_UP_TO_4),  # exactly 4 SMMLV
        (7_003_621, None),  # over 4: no row, no caja subsidy
        (0, IncomeBracket.UP_TO_2),
    ],
)
def test_locate_income_places_the_limits(income: int, expected: IncomeBracket | None) -> None:
    located = locate_income(income, WAGE_2026, BRACKETS)
    assert (located.bracket if located else None) == expected


def test_locate_income_refuses_a_negative_income_or_wage() -> None:
    with pytest.raises(DomainValidationError):
        locate_income(-1, WAGE_2026, BRACKETS)
    with pytest.raises(DomainValidationError):
        locate_income(3_000_000, 0, BRACKETS)


def test_locate_income_without_brackets_is_none() -> None:
    assert locate_income(3_000_000, WAGE_2026, []) is None


@pytest.mark.parametrize("bracket", [IncomeBracket.OVER_4, IncomeBracket.UNDISCLOSED])
def test_brackets_without_a_row_are_refused(bracket: IncomeBracket) -> None:
    with pytest.raises(DomainValidationError):
        _bracket(bracket, 4, 6, 10)


@pytest.mark.parametrize(
    "changes",
    [
        {"min_income_smmlv": Decimal(3), "max_income_smmlv": Decimal(2)},
        {"max_subsidy_smmlv": Decimal(0)},
        {"max_price_share_pct": Decimal(101)},
        {"heading": " "},
        {"valid_to": date(2019, 8, 26)},
    ],
)
def test_bracket_invariants(changes: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        replace(BRACKETS[0], **changes)  # type: ignore[arg-type]


def test_in_force_on_is_half_open() -> None:
    row = BRACKETS[0]
    assert not row.in_force_on(date(2019, 8, 25))
    assert row.in_force_on(date(2019, 8, 26))
    ended = replace(row, valid_to=date(2026, 1, 1))
    assert ended.in_force_on(date(2025, 12, 31))
    assert not ended.in_force_on(date(2026, 1, 1))


def test_profile_context_is_built_from_the_codes() -> None:
    text = profile_context(SubsidyProfile(IncomeBracket.UP_TO_2, CajaOption.COMFAMA))
    assert "up_to_2 (up to 2 SMMLV)" in text
    assert "comfama (Comfama)" in text
    assert "only when the question needs it" in text
    assert "caja_subsidy_bracket" in text


def test_profile_context_says_a_none_caja_is_not_affiliated() -> None:
    text = profile_context(SubsidyProfile(IncomeBracket.OVER_4, CajaOption.NONE))
    assert "only for affiliates" in text


def test_undisclosed_profile() -> None:
    both = SubsidyProfile(IncomeBracket.UNDISCLOSED, CajaOption.UNDISCLOSED)
    assert both.undisclosed
    assert not SubsidyProfile(IncomeBracket.UNDISCLOSED, CajaOption.COMFAMA).undisclosed


def test_scrub_profile_codes() -> None:
    scrubbed = scrub_profile_codes('{"bracket":"over_2_up_to_4"}')
    assert scrubbed == '{"bracket":"[perfil de subsidio]"}'
    assert scrub_profile_codes("Comfama y up_to_2") == "Comfama y [perfil de subsidio]"
    assert scrub_profile_codes("hasta 2 SMMLV") == "hasta 2 SMMLV"
