"""Mailer over Amazon SES (API v2), with attachments."""

from email.message import EmailMessage
from email.policy import EmailPolicy
from typing import Any, Protocol

from botocore.exceptions import BotoCoreError, ClientError

from sobreplano.domain.errors import MailError
from sobreplano.domain.mail import Email


class SesClient(Protocol):
    """The one boto3 sesv2 client method this mailer needs, so tests can pass a fake."""

    def send_email(self, **kwargs: Any) -> object: ...


class _WholeHeaders(EmailPolicy):
    """The default policy, but a message's own headers are never folded nor encoded.

    A URL longer than a line would become an RFC 2047 encoded word, and mail clients would not
    find the address in List-Unsubscribe.
    """

    def fold_binary(self, name: str, value: str) -> bytes:
        """The header in one line if it is one of List-*, else as the default policy does."""
        if name.startswith("List-"):
            return f"{name}: {value}{self.linesep}".encode("ascii")
        return super().fold_binary(name, value)


class SesMailer:
    """Sends every email from one address, to whom the email names or to the default recipient.

    While the SES account is in the sandbox, every recipient must be a verified address. With a
    configuration set, SES publishes the bounces and complaints of these emails.
    """

    def __init__(
        self,
        client: SesClient,
        sender: str,
        recipient: str | None = None,
        configuration_set: str | None = None,
    ) -> None:
        self._client = client
        self._sender = sender
        self._recipient = recipient
        self._configuration_set = configuration_set

    def send(self, email: Email) -> None:
        """Send the email.

        Raises:
            MailError: if nobody is to receive it, or SES refuses it or does not answer. The
                addresses are not in the message.
        """
        recipient = email.to or self._recipient
        if not recipient:
            raise MailError("the email has no recipient")
        request: dict[str, Any] = {
            "FromEmailAddress": self._sender,
            "Destination": {"ToAddresses": [recipient]},
            "Content": {"Raw": {"Data": self._message(email, recipient).as_bytes()}},
        }
        if self._configuration_set:
            request["ConfigurationSetName"] = self._configuration_set
        try:
            self._client.send_email(**request)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "unknown")
            raise MailError(f"SES refused the email: {code}") from None
        except BotoCoreError as error:
            raise MailError(f"SES did not answer: {type(error).__name__}") from None

    def _message(self, email: Email, recipient: str) -> EmailMessage:
        message = EmailMessage(policy=_WholeHeaders())
        message["From"] = f"Sobreplano <{self._sender}>"
        message["To"] = recipient
        message["Subject"] = email.subject
        for name, value in email.headers.items():
            message[name] = value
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
