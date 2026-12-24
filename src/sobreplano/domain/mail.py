"""An email: the owner's reports (SPEC 16) and the alerts people ask for (SPEC 17b)."""

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Attachment:
    """A text file attached to an email, in UTF-8."""

    filename: str
    media_type: str  # "text/html", "text/csv"
    content: str


@dataclass(frozen=True)
class Email:
    """A message in plain text and HTML. The sender is configuration, and the recipient too
    unless the message names one."""

    subject: str
    text: str
    html: str
    attachments: tuple[Attachment, ...] = ()
    to: str | None = field(default=None, repr=False)  # a person's address: never in a log
    headers: Mapping[str, str] = field(default_factory=dict[str, str], repr=False)
