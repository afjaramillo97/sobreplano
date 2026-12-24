"""What a person chooses to keep in their account (SPEC 17b, part B): simulation, profile, answers.

The simulation and the subsidy profile need the `account_sync` permission; the advisor's answers
are covered by the account's own. None of it is ever sent to the model from here.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.finance import (
    MAX_PLAN_MONTHS,
    MAX_RATE_EA_PCT,
    MAX_YEARS,
    MIN_DOWN_PAYMENT_PCT,
    MIN_YEARS,
)

MAX_NOTES = 50
# An answer is one model call of at most 1,024 tokens: this leaves room to spare.
MAX_NOTE_LENGTH = 10_000
MAX_NOTE_PROJECTS = 6  # as many as an answer names
MAX_PESOS = 2**53 - 1  # the largest whole number the browser counts exactly


@dataclass(frozen=True)
class Simulation:
    """What the calculator starts from. The amounts stay out of repr: never in a log.

    Raises:
        DomainValidationError: if a value is outside what the calculator accepts.
    """

    income_cop: int | None = field(repr=False)
    savings_cop: int | None = field(repr=False)
    vis: bool
    months_to_delivery: int | None
    rate_ea_pct: Decimal | None  # None: the site's reference rate of the day
    years: int
    down_payment_pct: Decimal

    def __post_init__(self) -> None:
        # The messages name the field, never its value.
        if self.income_cop is not None and not 1 <= self.income_cop <= MAX_PESOS:
            raise DomainValidationError("income_cop is out of range")
        if self.savings_cop is not None and not 0 <= self.savings_cop <= MAX_PESOS:
            raise DomainValidationError("savings_cop is out of range")
        if self.months_to_delivery is not None and not (
            1 <= self.months_to_delivery <= MAX_PLAN_MONTHS
        ):
            raise DomainValidationError("months_to_delivery is out of range")
        if self.rate_ea_pct is not None and not 0 < self.rate_ea_pct <= MAX_RATE_EA_PCT:
            raise DomainValidationError("rate_ea_pct is out of range")
        if not MIN_YEARS <= self.years <= MAX_YEARS:
            raise DomainValidationError("years is out of range")
        if not MIN_DOWN_PAYMENT_PCT <= self.down_payment_pct < 100:
            raise DomainValidationError("down_payment_pct is out of range")


@dataclass(frozen=True)
class Saved[T]:
    """Something kept in the account and when it was last saved."""

    value: T
    saved_at: datetime


@dataclass(frozen=True)
class AdvisorNote:
    """An answer of the advisor the person kept: never their question, never updated.

    Raises:
        DomainValidationError: if the text is empty, too long or has a NUL, which Postgres cannot
            store, or it names too many projects.
    """

    id: UUID
    user_id: UUID
    text: str = field(repr=False)
    answered_on: date
    projects: tuple[str, ...]  # slugs, in the order the answer names them
    created_at: datetime | None = None  # the database sets it

    def __post_init__(self) -> None:
        if not self.text.strip() or len(self.text) > MAX_NOTE_LENGTH or "\x00" in self.text:
            raise DomainValidationError(f"text must have 1 to {MAX_NOTE_LENGTH} characters")
        if len(self.projects) > MAX_NOTE_PROJECTS:
            raise DomainValidationError(f"a note names at most {MAX_NOTE_PROJECTS} projects")
