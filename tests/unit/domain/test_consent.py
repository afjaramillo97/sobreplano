"""Unit tests for the notice hash, consent events and whether a permission is current."""

from dataclasses import replace
from datetime import date
from uuid import uuid4

import pytest

from sobreplano.domain.consent import (
    ConsentChannel,
    ConsentEvent,
    ConsentPurpose,
    PurposeStatus,
    is_current,
    normalize_notice,
    notice_hash,
)
from sobreplano.domain.errors import DomainValidationError

NOTICE = "**Tu perfil**\n\nTexto del aviso.\n\n- [ ] Autorizo.\n- [ ] Confirmo que soy mayor.\n"
HASH = notice_hash(NOTICE)


def _event(**changes: object) -> ConsentEvent:
    event = ConsentEvent(
        subject_ref=uuid4(),
        purpose_code="advisor_profile",
        purpose_version=1,
        granted=True,
        age_confirmed=True,
        notice_version=1,
        notice_hash=HASH,
        policy_version=1,
        channel=ConsentChannel.WEB,
        locale="es",
    )
    return replace(event, **changes)  # type: ignore[arg-type]


def test_hash_ignores_trailing_spaces_and_crlf() -> None:
    assert notice_hash(NOTICE.replace("\n", "  \r\n")) == HASH
    assert notice_hash(NOTICE.replace("\n", "\t\r")) == HASH


def test_hash_ignores_the_unicode_form() -> None:
    decomposed = "Itagüí"  # ü and a combining acute, NFD
    assert notice_hash(decomposed) == notice_hash("Itagüí")


def test_hash_changes_with_a_word() -> None:
    assert notice_hash(NOTICE.replace("Texto", "Textos")) != HASH


def test_normalize_keeps_inner_spaces_and_blank_lines() -> None:
    assert normalize_notice("a  b \n\n c\t\n") == "a  b\n\n c\n"


def test_hash_is_lowercase_hex_sha256() -> None:
    assert len(HASH) == 64
    assert HASH.lower() == HASH


def test_granted_without_age_is_refused() -> None:
    with pytest.raises(DomainValidationError):
        _event(age_confirmed=False)
    assert not _event(granted=False, age_confirmed=False).granted


@pytest.mark.parametrize(
    "changes",
    [{"purpose_version": 0}, {"notice_version": 0}, {"policy_version": 0}, {"notice_hash": "x"}],
)
def test_event_invariants(changes: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        _event(**changes)


def test_is_current() -> None:
    assert is_current(_event(), 1)
    assert not is_current(None, 1)
    assert not is_current(_event(granted=False, age_confirmed=False), 1)  # withdrawn
    assert not is_current(_event(purpose_version=1), 2)  # a yes to another version


def test_purpose_invariants() -> None:
    purpose = ConsentPurpose(
        "advisor_profile", 1, PurposeStatus.ACTIVE, {"es": HASH, "en": HASH}, date(2026, 12, 20)
    )
    assert purpose.notice_hashes["es"] == HASH
    with pytest.raises(DomainValidationError):
        replace(purpose, notice_hashes={"es": "not-a-hash"})
    with pytest.raises(DomainValidationError):
        replace(purpose, version=0)
    with pytest.raises(DomainValidationError):
        replace(purpose, code="")
