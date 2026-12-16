"""Unit tests for reading official sources: text, fingerprint and the TLS trust store."""

import ssl
from pathlib import Path

import pytest

from sobreplano.domain.errors import SourceCheckError
from sobreplano.infrastructure.regulations.source_text import (
    SourceFormat,
    source_sha256,
    source_text,
)
from sobreplano.infrastructure.regulations.tls import official_sources_context

FIXTURES = Path(__file__).parents[2] / "fixtures" / "regulations"


def test_pdf_text_is_extracted() -> None:
    text = source_text((FIXTURES / "decreto-prueba.pdf").read_bytes(), SourceFormat.PDF)
    assert text is not None
    assert "cuarenta por ciento (40%)" in text
    assert "créditos de vivienda" in text


def test_an_unreadable_pdf_is_a_source_error() -> None:
    with pytest.raises(SourceCheckError, match="unreadable PDF"):
        source_text(b"%PDF-1.4 truncated", SourceFormat.PDF)


def test_html_declared_latin1_but_served_utf8_is_read_as_utf8() -> None:
    # funcionpublica.gov.co declares ISO-8859-1 and serves UTF-8.
    text = source_text((FIXTURES / "decreto-257.html").read_bytes(), SourceFormat.HTML)
    assert text is not None
    assert "Límite para la primera cuota" in text
    assert "var x" not in text  # scripts are dropped


def test_html_in_latin1_is_still_read() -> None:
    html = "<html><body><p>Límite</p></body></html>".encode("latin-1")
    assert "Límite" in (source_text(html, SourceFormat.HTML) or "")


def test_word_documents_are_not_extracted() -> None:
    assert source_text(b"\xd0\xcf\x11\xe0 word", SourceFormat.DOC) is None


def test_html_fingerprint_ignores_markup_and_spacing_but_pdf_uses_bytes() -> None:
    assert source_sha256(b"<p>a</p>", "uno   dos\n") == source_sha256(b"<div>b</div>", "uno dos")
    assert source_sha256(b"%PDF-1", "uno") != source_sha256(b"%PDF-2", "uno")


def test_the_trust_store_adds_the_two_missing_intermediates() -> None:
    context = official_sources_context()
    assert context.verify_mode is ssl.CERT_REQUIRED
    subjects = {
        dict(item[0] for item in cert["subject"]).get("commonName")  # type: ignore[index]
        for cert in context.get_ca_certs()
    }
    assert {"GlobalSign GCC R46 AlphaSSL CA 2025", "YR1"} <= subjects
