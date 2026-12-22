"""An email to the owner: the weekly health report and the monthly developer reports (SPEC 16)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Attachment:
    """A text file attached to an email, in UTF-8."""

    filename: str
    media_type: str  # "text/html", "text/csv"
    content: str


@dataclass(frozen=True)
class Email:
    """A message in plain text and HTML; who sends and receives it is configuration."""

    subject: str
    text: str
    html: str
    attachments: tuple[Attachment, ...] = ()
