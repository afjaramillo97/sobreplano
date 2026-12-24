"""What an account follows and which emails it wants about it (SPEC 17b).

Following and being emailed are two permissions: without the `alerts` one, nothing here is sent.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sobreplano.domain.changes import Change
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.search import SearchCriteria

MAX_FOLLOWED_PROJECTS = 50
MAX_SAVED_SEARCHES = 10
MAX_SEARCH_NAME_LENGTH = 60


class AlertFrequency(StrEnum):
    """How often the email about followed projects and searches may arrive."""

    DAILY = "daily"
    WEEKLY = "weekly"  # the first working day of the week


class NewsTopic(StrEnum):
    """The news a person can ask for, each on its own."""

    SUBSIDY = "subsidy"
    WAGE = "wage"


class PauseReason(StrEnum):
    """Why the emails of an account stopped without the person asking."""

    BOUNCE = "bounce"
    COMPLAINT = "complaint"


class Review(StrEnum):
    """What the owner decided about a held change."""

    RELEASED = "released"
    DISCARDED = "discarded"


class SendKind(StrEnum):
    """What an email was: the changes of a day, or one piece of news."""

    CHANGES = "changes"
    NEWS = "news"


@dataclass(frozen=True)
class SavedSearch:
    """A search of an account, with the name the person gave it.

    Raises:
        DomainValidationError: if the name is not 1 to 60 printable characters without spaces
            around, or the search asks for nothing.
    """

    id: UUID
    user_id: UUID
    name: str
    criteria: SearchCriteria
    created_at: datetime | None = None  # the database sets it

    def __post_init__(self) -> None:
        if not 1 <= len(self.name) <= MAX_SEARCH_NAME_LENGTH or self.name != self.name.strip():
            raise DomainValidationError(f"name must have 1 to {MAX_SEARCH_NAME_LENGTH} characters")
        if not self.name.isprintable():
            raise DomainValidationError("name has control characters")
        if self.criteria.is_empty:
            raise DomainValidationError("a saved search needs at least one filter")


@dataclass(frozen=True)
class AlertPreferences:
    """What an account wants to be told; the permission itself is a consent event.

    These defaults are the only ones: an account that never chose has no row, and gets them.
    """

    projects: bool = True
    searches: bool = True
    subsidy: bool = False
    wage: bool = False
    frequency: AlertFrequency = AlertFrequency.WEEKLY
    paused_reason: PauseReason | None = None
    resumed_at: datetime | None = None  # nothing from before is sent

    def wants(self, topic: NewsTopic) -> bool:
        """Whether the person asked for that topic."""
        return self.subsidy if topic is NewsTopic.SUBSIDY else self.wage


@dataclass(frozen=True)
class AlertRecipient:
    """An account that asked for the emails and may get them."""

    user_id: UUID
    email: str = field(repr=False)  # never in a log nor in a traceback
    granted_at: datetime
    preferences: AlertPreferences

    @property
    def since(self) -> datetime:
        """The first moment anything may be told from."""
        resumed = self.preferences.resumed_at
        return self.granted_at if resumed is None else max(self.granted_at, resumed)


@dataclass(frozen=True)
class StoredChange:
    """A change as it was stored, and what the owner decided if it was held."""

    id: UUID
    change: Change
    created_at: datetime
    review: Review | None = None
    reviewed_at: datetime | None = None

    @property
    def available_at(self) -> datetime | None:
        """Since when it may be sent: at once, on its release, or never (None)."""
        if self.change.held is None:
            return self.created_at
        return self.reviewed_at if self.review is Review.RELEASED else None
