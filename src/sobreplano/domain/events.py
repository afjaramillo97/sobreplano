"""What a visit counts as (SPEC 16, SPEC 17a): daily totals, never who made it."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class EventKind(StrEnum):
    """A view of a project's page, or a click on one of its links."""

    VIEW = "view"
    SITE = "site"
    WHATSAPP = "whatsapp"
    TOUR = "tour"
    VIDEO = "video"
    PLAN = "plan"
    ADVISOR_LINK = "advisor_link"


class SiteEventKind(StrEnum):
    """What is counted of the site as a whole; each has a detail from a closed list."""

    AUTH_PROMPT = "auth_prompt"  # an invitation to open an account was shown; detail: its reason
    ACCOUNT_CREATED = "account_created"  # detail: the reason of the invitation
    SIGN_IN_METHOD = "sign_in_method"  # of an account just created; detail: google or email


@dataclass(frozen=True)
class SiteTotals:
    """What the site counted between two days, both included."""

    since: date
    until: date
    project_views: int
    counts: Mapping[tuple[SiteEventKind, str], int]  # by kind and detail; absent means zero

    def of(self, kind: SiteEventKind, detail: str) -> int:
        """The total of a kind and detail."""
        return self.counts.get((kind, detail), 0)
