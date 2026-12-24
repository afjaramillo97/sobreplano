"""Unit: the limits of what an account keeps, and that a log cannot show it."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from sobreplano.domain.account_data import MAX_NOTE_LENGTH, MAX_PESOS, AdvisorNote, Simulation
from sobreplano.domain.errors import DomainValidationError

GOOD: dict[str, Any] = {
    "income_cop": 8_000_000,
    "savings_cop": 90_000_000,
    "vis": False,
    "months_to_delivery": 24,
    "rate_ea_pct": Decimal("15.45"),
    "years": 20,
    "down_payment_pct": Decimal(30),
}


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"income_cop": None, "savings_cop": None, "months_to_delivery": None, "rate_ea_pct": None},
        {"income_cop": 1, "savings_cop": 0, "months_to_delivery": 1, "years": 5},
        {"income_cop": MAX_PESOS, "savings_cop": MAX_PESOS, "months_to_delivery": 60, "years": 30},
        {"rate_ea_pct": Decimal(40), "down_payment_pct": Decimal(20)},
        {"down_payment_pct": Decimal("99.9")},
    ],
)
def test_it_takes_what_the_calculator_takes(changes: dict[str, Any]) -> None:
    Simulation(**{**GOOD, **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"income_cop": 0},
        {"income_cop": MAX_PESOS + 1},
        {"savings_cop": -1},
        {"savings_cop": MAX_PESOS + 1},
        {"months_to_delivery": 0},
        {"months_to_delivery": 61},
        {"rate_ea_pct": Decimal(0)},
        {"rate_ea_pct": Decimal("40.01")},
        {"years": 4},
        {"years": 31},
        {"down_payment_pct": Decimal("19.99")},
        {"down_payment_pct": Decimal(100)},
    ],
)
def test_out_of_range_is_refused_naming_the_field_and_not_the_value(
    changes: dict[str, Any],
) -> None:
    with pytest.raises(DomainValidationError) as error:
        Simulation(**{**GOOD, **changes})
    ((name, value),) = changes.items()
    assert name in str(error.value) and str(value) not in str(error.value).split()


def test_the_amounts_and_the_answer_stay_out_of_repr() -> None:
    shown = repr(Simulation(**GOOD))
    assert "8000000" not in shown and "90000000" not in shown
    note = AdvisorNote(uuid4(), uuid4(), "Con 8 millones te alcanza.", date(2026, 12, 24), ())
    assert "8 millones" not in repr(note)


@pytest.mark.parametrize(
    ("text", "projects"),
    [("", ()), (" \n", ()), ("a" * (MAX_NOTE_LENGTH + 1), ()), ("a\x00b", ()), ("a", ("x",) * 7)],
)
def test_a_bad_note_is_refused(text: str, projects: tuple[str, ...]) -> None:
    with pytest.raises(DomainValidationError):
        AdvisorNote(uuid4(), uuid4(), text, date(2026, 12, 24), projects)
