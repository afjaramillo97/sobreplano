"""Domain-level exceptions."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # advisor.py imports DomainValidationError from here; only the type is needed.
    from sobreplano.domain.advisor import LlmCall


class DomainValidationError(ValueError):
    """Raised when a domain entity is built with values that break its invariants."""


class FetchError(Exception):
    """Raised when a page cannot be fetched: network error, timeout, redirects or robots.txt."""


class PageParseError(Exception):
    """Raised when an in-scope page lacks a structured field the parser needs (canonical, map)."""


class ExtractionError(Exception):
    """Raised when the model gives no usable extraction: refusal, cut-off, empty or no API key."""


class EmbeddingError(Exception):
    """Raised when texts cannot be embedded: no API key, the provider fails or a size mismatch."""


class RegulationSearchError(Exception):
    """Raised when the corpus cannot answer a search: its vectors come from another model."""


class SourceCheckError(Exception):
    """Raised when a corpus text does not match its official source or fails validation."""


class WatchSourceError(Exception):
    """Raised when a watched source cannot be read: network, HTTP status, quota or its format."""


class WatchActionError(Exception):
    """Raised when the corpus watch cannot act: GitHub refuses, or a wage row cannot be added."""


class ClassificationError(Exception):
    """Raised when a watched item cannot be classified: no API key, the provider fails or the
    answer is cut off, refused or empty."""


class DuplicateObservationError(Exception):
    """Raised by a repository when the unit type already has an observation that day."""


class AdvisorUnavailableError(Exception):
    """Raised when the advisor cannot reach its model: no API key or the provider fails."""


class AdvisorBudgetExceededError(Exception):
    """Raised when the advisor's daily budget in USD is spent; the model is not called."""


class AdvisorReservedBudgetError(AdvisorBudgetExceededError):
    """Raised when only the part of the budget kept for the accounts is left."""


class AdvisorTurnLimitError(Exception):
    """Raised when a conversation already has the maximum number of messages."""


class AdvisorThreadNotFoundError(Exception):
    """Raised when a thread_id is unknown or the conversation was deleted."""


class AdvisorLimitError(Exception):
    """Raised when one message needs more tool rounds than allowed.

    Carries the LLM calls made before giving up, so their cost is still recorded.
    """

    def __init__(self, message: str, llm_calls: "list[LlmCall]") -> None:
        super().__init__(message)
        self.llm_calls = llm_calls


class ConsentRejectedError(Exception):
    """Raised when a consent event does not match a purpose in force or the notice it shows."""


class InvalidTokenError(Exception):
    """Raised when an access token is not ours, is expired or its user is gone."""


class IdentityUnavailableError(Exception):
    """Raised when a token cannot be checked now: the signing keys cannot be read."""


class AccountLimitError(Exception):
    """Raised when an account already keeps as many projects, searches or answers as it may."""


class PermissionRequiredError(Exception):
    """Raised when something needs a permission the person has not given."""


class RateLimitStoreError(Exception):
    """Raised when the rate limit counters cannot be read or written."""


class MailError(Exception):
    """Raised when an email could not be handed to the mail service."""


class NewsError(Exception):
    """Raised when a piece of news may not be sent now (SPEC 17b)."""
