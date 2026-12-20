"""Caja subsidy brackets for new housing, where a household income falls, and the subsidy profile.

The cajas' subsidy for new housing depends only on the household's income in minimum wages
(Decreto 1077 de 2015, arts. 2.1.1.1.1.1.8 and 2.1.1.1.1.1.9). Placing an income in a bracket is
arithmetic, so the code does it, never the model (SPEC 15b).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sobreplano.domain.errors import DomainValidationError


class IncomeBracket(StrEnum):
    """Household monthly income range, in minimum wages (SMMLV), as the profile stores it."""

    UP_TO_2 = "up_to_2"
    OVER_2_UP_TO_4 = "over_2_up_to_4"
    OVER_4 = "over_4"
    UNDISCLOSED = "undisclosed"


class ProfileStatus(StrEnum):
    """What happened to the profile a message brought: used, not sent, or refused for lack of a
    permission in force (the turn then runs without it)."""

    USED = "used"
    NOT_SENT = "not_sent"
    CONSENT_MISSING = "consent_missing"


class CajaOption(StrEnum):
    """The household's family compensation fund (caja de compensación), as the profile stores it."""

    COMFAMA = "comfama"
    COMFENALCO_ANTIOQUIA = "comfenalco_antioquia"
    OTHER = "other"
    NONE = "none"
    UNDISCLOSED = "undisclosed"


INCOME_BRACKET_LABELS: dict[IncomeBracket, str] = {
    IncomeBracket.UP_TO_2: "up to 2 SMMLV",
    IncomeBracket.OVER_2_UP_TO_4: "more than 2 and up to 4 SMMLV",
    IncomeBracket.OVER_4: "more than 4 SMMLV",
    IncomeBracket.UNDISCLOSED: "prefers not to say",
}

CAJA_LABELS: dict[CajaOption, str] = {
    CajaOption.COMFAMA: "Comfama",
    CajaOption.COMFENALCO_ANTIOQUIA: "Comfenalco Antioquia",
    CajaOption.OTHER: "another caja",
    CajaOption.NONE: "not affiliated to any caja (the caja subsidy is only for affiliates)",
    CajaOption.UNDISCLOSED: "prefers not to say",
}

# Only the bounded brackets have a row: over 4 SMMLV the cajas' table has no subsidy.
_BRACKETS_WITH_ROW = frozenset({IncomeBracket.UP_TO_2, IncomeBracket.OVER_2_UP_TO_4})


@dataclass(frozen=True)
class SubsidyBracket:
    """A row of the cajas' table for new housing: an income range and its maximum subsidy.

    The range is (min_income_smmlv, max_income_smmlv]: the upper bound is inclusive ("hasta 2"
    includes exactly 2 SMMLV) and the lower one exclusive, except a lower bound of 0.

    Raises:
        DomainValidationError: if the bracket has no row (over_4, undisclosed), the bounds are
            not 0 <= min < max, the subsidy is not > 0, the price share is not in (0, 100],
            the passage is empty or valid_to is not after valid_from.
    """

    bracket: IncomeBracket
    min_income_smmlv: Decimal
    max_income_smmlv: Decimal
    max_subsidy_smmlv: Decimal
    max_price_share_pct: Decimal
    document_slug: str
    heading: str
    valid_from: date
    valid_to: date | None = None

    def __post_init__(self) -> None:
        if self.bracket not in _BRACKETS_WITH_ROW:
            raise DomainValidationError(f"bracket {self.bracket!r} has no row in the table")
        if not 0 <= self.min_income_smmlv < self.max_income_smmlv:
            raise DomainValidationError(
                "income bounds must be 0 <= min < max, got "
                f"{self.min_income_smmlv} and {self.max_income_smmlv}"
            )
        if self.max_subsidy_smmlv <= 0:
            raise DomainValidationError(
                f"max_subsidy_smmlv must be > 0, got {self.max_subsidy_smmlv}"
            )
        if not 0 < self.max_price_share_pct <= 100:
            raise DomainValidationError(
                f"max_price_share_pct must be in (0, 100], got {self.max_price_share_pct}"
            )
        if not self.document_slug.strip() or not self.heading.strip():
            raise DomainValidationError("document_slug and heading must not be empty")
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise DomainValidationError(
                f"valid_to {self.valid_to} must be after valid_from {self.valid_from}"
            )

    def in_force_on(self, day: date) -> bool:
        """Whether the row rules on day: valid_from inclusive, valid_to exclusive."""
        return self.valid_from <= day and (self.valid_to is None or day < self.valid_to)


type BracketKey = tuple[IncomeBracket, date]  # how a stored bracket is found: code and start


def bracket_key(bracket: SubsidyBracket) -> BracketKey:
    """The key of a bracket row: its code and the day it starts ruling (housing is always new)."""
    return (bracket.bracket, bracket.valid_from)


def locate_income(
    monthly_income_cop: int, minimum_wage_cop: int, brackets: Sequence[SubsidyBracket]
) -> SubsidyBracket | None:
    """The bracket a household monthly income falls in, or None when no row covers it.

    Computed with Decimal and no rounding: 2 SMMLV of 2026 (1,750,905) is exactly 3,501,810,
    which is still "hasta 2". None means above every row (over 4 SMMLV: no caja subsidy).

    Raises:
        DomainValidationError: if the income is negative or the minimum wage is not > 0.
    """
    if monthly_income_cop < 0:
        raise DomainValidationError(f"monthly_income_cop must be >= 0, got {monthly_income_cop}")
    if minimum_wage_cop <= 0:
        raise DomainValidationError(f"minimum_wage_cop must be > 0, got {minimum_wage_cop}")
    income = Decimal(monthly_income_cop)
    wage = Decimal(minimum_wage_cop)
    for bracket in brackets:
        # Compared in pesos so that 2 SMMLV is exact (a division could leave 1.99999...).
        lower = bracket.min_income_smmlv * wage
        upper = bracket.max_income_smmlv * wage
        if (income > lower or (lower == 0 and income == 0)) and income <= upper:
            return bracket
    return None


@dataclass(frozen=True)
class SubsidyProfile:
    """The subsidy profile the person authorized: two codes, never free text."""

    income_bracket: IncomeBracket
    caja: CajaOption

    @property
    def undisclosed(self) -> bool:
        """Whether the person preferred not to say both fields: the profile then says nothing."""
        return (
            self.income_bracket is IncomeBracket.UNDISCLOSED and self.caja is CajaOption.UNDISCLOSED
        )


# The first words of the profile's system message: tracing masks the message by them.
PROFILE_CONTEXT_HEADER = "Subsidy profile the person authorized for this conversation"
PROFILE_PLACEHOLDER = "[perfil de subsidio]"
# The codes that would tell a stored text which bracket or caja a household has. Longest first,
# and none inside another. "comfama" is left out: it is also the caja's name in plain answers.
PROFILE_CODES = ("over_2_up_to_4", "comfenalco_antioquia", "up_to_2", "over_4", "income_bracket")


def scrub_profile_codes(text: str) -> str:
    """The text with every bracket or caja code replaced by "[perfil de subsidio]".

    For what is stored or traced: a caja_subsidy_bracket call and its result name the bracket.
    """
    for code in PROFILE_CODES:
        text = text.replace(code, PROFILE_PLACEHOLDER)
    return text


def profile_context(profile: SubsidyProfile) -> str:
    """The profile as a system message for the advisor, built only from its codes.

    Because the text comes from fixed labels, the profile is not an injection surface. It tells
    the model to use the profile only when the question needs it.
    """
    income = profile.income_bracket
    caja = profile.caja
    return (
        f"{PROFILE_CONTEXT_HEADER} (household data, not a question):\n"
        f"- household monthly income bracket: {income.value} ({INCOME_BRACKET_LABELS[income]})\n"
        f"- caja de compensación: {caja.value} ({CAJA_LABELS[caja]})\n"
        "Use it only when the question needs it, and then say that the answer uses their "
        "profile. A field that is 'undisclosed' is unknown: answer as without it. Do not ask "
        "again for these data. To turn the bracket into amounts, call caja_subsidy_bracket "
        "with this bracket."
    )
