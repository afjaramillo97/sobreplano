"""The SES mailer with a fake client: the message it builds and how it fails."""

import email
from dataclasses import replace
from email import policy
from typing import Any

import pytest
from botocore.exceptions import ClientError

from sobreplano.domain.errors import MailError
from sobreplano.domain.mail import Attachment, Email
from sobreplano.infrastructure.mail.ses_mailer import SesMailer

REPORT = Email(
    subject="Salud del catálogo",
    text="Sin novedades.",
    html="<p>Sin novedades.</p>",
    attachments=(Attachment("capital-2026-12.csv", "text/csv", "proyecto,clics\nÁrbol,3\n"),),
)


class FakeSes:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._error = error

    def send_email(self, **kwargs: Any) -> object:
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return {}


def test_it_sends_text_html_and_attachments_between_the_configured_addresses() -> None:
    client = FakeSes()
    SesMailer(client, "informes@example.com", "owner@example.com").send(REPORT)

    [call] = client.calls
    assert call["FromEmailAddress"] == "informes@example.com"
    assert call["Destination"] == {"ToAddresses": ["owner@example.com"]}
    message = email.message_from_bytes(call["Content"]["Raw"]["Data"], policy=policy.default)
    assert message["Subject"] == "Salud del catálogo"
    plain, html = message.get_body(("plain",)), message.get_body(("html",))
    assert plain is not None and plain.get_content().strip() == "Sin novedades."
    assert html is not None and "<p>" in html.get_content()
    [attachment] = message.iter_attachments()
    assert attachment.get_filename() == "capital-2026-12.csv"
    assert "Árbol,3" in attachment.get_content()


def test_a_refusal_is_a_mail_error_without_the_addresses() -> None:
    refused = ClientError(
        {"Error": {"Code": "MessageRejected", "Message": "owner@example.com is not verified"}},
        "SendEmail",
    )
    mailer = SesMailer(FakeSes(refused), "informes@example.com", "owner@example.com")
    with pytest.raises(MailError, match="MessageRejected") as raised:
        mailer.send(REPORT)
    assert "owner@example.com" not in str(raised.value)


UNSUBSCRIBE = f"<https://viviendasobreplano.com/api/alerts/unsubscribe?token={'a' * 64}>"


def test_an_alert_goes_to_whom_it_names_with_its_configuration_set() -> None:
    client = FakeSes()
    alert = replace(REPORT, to="ana@example.com")
    SesMailer(client, "alertas@example.com", configuration_set="alerts").send(alert)
    [call] = client.calls
    assert call["Destination"] == {"ToAddresses": ["ana@example.com"]}
    assert call["ConfigurationSetName"] == "alerts"
    assert "ana@example.com" not in repr(alert)


def test_the_unsubscribe_headers_leave_whole() -> None:
    # Folded, the address would be an encoded word that no mail client reads.
    client = FakeSes()
    headers = {
        "List-Unsubscribe": UNSUBSCRIBE,
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    alert = replace(REPORT, subject="Velvet bajó a $\u00a0605.000.000", headers=headers)
    SesMailer(client, "alertas@example.com", "ana@example.com").send(alert)
    lines = client.calls[0]["Content"]["Raw"]["Data"].decode().splitlines()
    assert f"List-Unsubscribe: {UNSUBSCRIBE}" in lines
    assert "List-Unsubscribe-Post: List-Unsubscribe=One-Click" in lines


def test_a_header_with_a_line_break_is_refused() -> None:
    alert = replace(REPORT, headers={"List-Unsubscribe": "<https://a>\nBcc: otra@example.com"})
    with pytest.raises(ValueError):
        SesMailer(FakeSes(), "alertas@example.com", "ana@example.com").send(alert)


def test_an_email_for_nobody_is_an_error() -> None:
    with pytest.raises(MailError, match="no recipient"):
        SesMailer(FakeSes(), "alertas@example.com").send(REPORT)
