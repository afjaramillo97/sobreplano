"""TLS trust for the official legal sources: certifi plus the intermediates two hosts omit."""

import ssl
from pathlib import Path

import certifi

INTERMEDIATES = Path(__file__).with_name("intermediates.pem")


def official_sources_context() -> ssl.SSLContext:
    """A verifying SSL context that also knows the intermediates in intermediates.pem.

    minvivienda.gov.co and funcionpublica.gov.co send an incomplete chain, which OpenSSL
    cannot complete by itself (SPEC 15a). Verification is never turned off.
    """
    context = ssl.create_default_context(cafile=certifi.where())
    context.load_verify_locations(cadata=INTERMEDIATES.read_text(encoding="ascii"))
    return context
