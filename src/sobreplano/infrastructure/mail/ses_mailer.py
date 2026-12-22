"""Mailer over Amazon SES (API v2), with attachments."""

from email.message import EmailMessage
from typing import Any, Protocol

from botocore.exceptions import BotoCoreError, ClientError

from sobreplano.domain.errors import MailError
from sobreplano.domain.mail import Email


class SesClient(Protocol):
    """The one boto3 sesv2 client method this mailer needs, so tests can pass a fake."""

    def send_email(self, **kwargs: Any) -> object: ...


class SesMailer:
    """Sends every email from one address to one address.

    While the SES account is in the sandbox, the recipient must be a verified address.
    """

    def __init__(self, client: SesClient, sender: str, recipient: str) -> None:
        self._client = client
        self._sender = sender
        self._recipient = recipient

    def send(self, email: Email) -> None:
        """Send the email.

        Raises:
            MailError: if SES refuses it or does not answer. The addresses are not in the message.
        """
        try:
            self._client.send_email(
                FromEmailAddress=self._sender,
                Destination={"ToAddresses": [self._recipient]},
                Content={"Raw": {"Data": self._message(email).as_bytes()}},
            )
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "unknown")
            raise MailError(f"SES refused the email: {code}") from None
        except BotoCoreError as error:
            raise MailError(f"SES did not answer: {type(error).__name__}") from None

    def _message(self, email: Email) -> EmailMessage:
        message = EmailMessage()
        message["From"] = f"Sobreplano <{self._sender}>"
        message["To"] = self._recipient
        message["Subject"] = email.subject
        message.set_content(email.text)
        message.add_alternative(email.html, subtype="html")
        for attachment in email.attachments:
            message.add_attachment(
                attachment.content.encode(),
                maintype="text",
                subtype=attachment.media_type.removeprefix("text/"),
                filename=attachment.filename,
                params={"charset": "utf-8"},
            )
        return message
