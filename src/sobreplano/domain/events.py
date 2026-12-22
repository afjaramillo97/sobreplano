"""What a visit counts as (SPEC 16, SPEC 17a): daily totals, never who made it."""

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
