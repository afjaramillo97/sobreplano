"""What a visit to a project counts as (SPEC 16): daily totals, never who made it."""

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
