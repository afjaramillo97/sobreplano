"""Accounts (SPEC 17a): who signed in, the account they opened, and what it lets them ask.

Supabase Auth keeps the identity (email, provider, sessions). Sobreplano adds a name to call the
person by and the record of their permission, nothing else.
"""

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sobreplano.domain.errors import DomainValidationError

MAX_DISPLAY_NAME_LENGTH = 40
# Downloading the data and deleting the account ask for a sign-in this recent.
RECENT_SIGN_IN = timedelta(minutes=15)
# Codes never used and sign-ups left at the last screen are deleted after this long.
UNFINISHED_ACCOUNT_AGE = timedelta(hours=24)


class SignInMethod(StrEnum):
    """How the person proved who they are."""

    EMAIL = "email"  # a six digit code
    GOOGLE = "google"


class PromptReason(StrEnum):
    """What the person was doing when the site offered them an account."""

    HEADER = "header"
    ADVISOR_QUOTA = "advisor_quota"
    ADVISOR_BUDGET = "advisor_budget"
    FOLLOW = "follow"  # the heart of a project (SPEC 17b)
    SAVED_SEARCH = "saved_search"
    TOPIC = "topic"  # the news about subsidies or the minimum wage
    SAVE_NOTE = "save_note"  # keeping an answer of the advisor
    SYNC = "sync"  # keeping the simulation or the profile in the account


@dataclass(frozen=True)
class Identity:
    """Who a verified access token belongs to. Built only from a token whose signature passed."""

    user_id: UUID
    session_id: UUID | None
    signed_in_at: datetime | None  # when they proved it, not when the token was renewed
    method: SignInMethod | None = None  # of this sign-in

    def signed_in_recently(self, now: datetime) -> bool:
        """Whether the sign-in is recent enough to download the data or delete the account."""
        return self.signed_in_at is not None and now - self.signed_in_at <= RECENT_SIGN_IN


@dataclass(frozen=True)
class AuthUser:
    """What Supabase Auth knows of a person that Sobreplano shows them."""

    id: UUID
    email: str
    sign_in_methods: tuple[SignInMethod, ...]
    created_at: datetime


@dataclass(frozen=True)
class Account:
    """An account whose last screen was completed.

    Raises:
        DomainValidationError: if the name is not already normalized and 1 to 40 characters.
    """

    user_id: UUID
    display_name: str
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if normalize_display_name(self.display_name) != self.display_name:
            raise DomainValidationError("display_name is not normalized")


@dataclass(frozen=True)
class AdvisorAllowance:
    """How much of the advisor's daily budget one kind of person may see spent before it stops.

    The limit is on the day's total spend, whoever caused it: stopping the anonymous questions
    earlier is what keeps the rest for the accounts.
    """

    has_account: bool
    budget_usd: Decimal


def advisor_allowance(
    *, has_account: bool, accounts_enabled: bool, total_usd: Decimal, anonymous_usd: Decimal
) -> AdvisorAllowance:
    """The budget that applies to a question. With accounts off everyone gets the whole one."""
    reserved = accounts_enabled and not has_account
    return AdvisorAllowance(has_account, min(total_usd, anonymous_usd) if reserved else total_usd)


def normalize_display_name(name: str) -> str:
    """The name as it is stored: Unicode NFC, single spaces, no spaces around.

    Raises:
        DomainValidationError: if it is empty, longer than 40 characters, or has control or
            invisible formatting characters, which could disguise the text around it.
    """
    normalized = " ".join(unicodedata.normalize("NFC", name).split())
    if not 1 <= len(normalized) <= MAX_DISPLAY_NAME_LENGTH:
        raise DomainValidationError(f"display_name must have 1 to {MAX_DISPLAY_NAME_LENGTH} chars")
    if any(unicodedata.category(char) in {"Cc", "Cf", "Co", "Cn", "Cs"} for char in normalized):
        raise DomainValidationError("display_name has control characters")
    return normalized
