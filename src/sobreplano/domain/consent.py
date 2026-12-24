"""Consent purposes, the append-only consent events, and the hash of the notice a person saw.

The proof of a permission is the exact text shown: each event stores the notice's version and its
SHA-256 over the normalized text (SPEC 15b; SIC, Rappi case).
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.language import Language

ADVISOR_PROFILE = "advisor_profile"  # the subsidy profile in the advisor (SPEC 15b)
ACCOUNT = "account"  # opening an account (SPEC 17a)
ALERTS = "alerts"  # emails about what the account follows (SPEC 17b)
ACCOUNT_SYNC = "account_sync"  # keeping the profile and the simulation in the account (SPEC 17b)

_TRAILING_SPACE = re.compile(r"[ \t]+$", re.MULTILINE)
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


class PurposeStatus(StrEnum):
    """Whether a purpose version may still be granted."""

    ACTIVE = "active"
    RETIRED = "retired"


class SubjectKind(StrEnum):
    """Who a consent event is about: an anonymous browser, or an account (SPEC 17a)."""

    ANON = "anon"
    USER = "user"  # subject_ref is the id in auth.users


class ConsentChannel(StrEnum):
    """Where the event was recorded."""

    WEB = "web"
    # A withdrawal received at datos@, recorded by hand, or the link of an alert (SPEC 17b).
    EMAIL = "email"


def normalize_notice(text: str) -> str:
    """The notice text as it is hashed: Unicode NFC, \\n line endings, no trailing spaces per line.

    The website build and the API read the same files and must reach the same hash.
    """
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _TRAILING_SPACE.sub("", text)


def notice_hash(text: str) -> str:
    """SHA-256, in lowercase hex, of the normalized notice text."""
    return hashlib.sha256(normalize_notice(text).encode()).hexdigest()


@dataclass(frozen=True)
class ConsentPurpose:
    """One version of a purpose and the hash of its notice in each language.

    Raises:
        DomainValidationError: if the code is empty, the version is not >= 1 or a hash is not
            64 lowercase hex characters.
    """

    code: str
    version: int
    status: PurposeStatus
    notice_hashes: Mapping[Language, str]
    created_on: date

    def __post_init__(self) -> None:
        if not self.code.strip():
            raise DomainValidationError("purpose code must not be empty")
        if self.version < 1:
            raise DomainValidationError(f"purpose version must be >= 1, got {self.version}")
        for language, digest in self.notice_hashes.items():
            if not _SHA256_HEX.fullmatch(digest):
                raise DomainValidationError(f"notice hash for {language!r} is not a SHA-256")


@dataclass(frozen=True)
class ConsentEvent:
    """A permission given, refused or withdrawn, as stored: never updated, never deleted.

    created_at is the server's time, set when the event is stored (None before).

    Raises:
        DomainValidationError: if a granted permission lacks the age confirmation, a version is
            not >= 1 or the notice hash is not 64 lowercase hex characters.
    """

    subject_ref: UUID
    purpose_code: str
    purpose_version: int
    granted: bool
    age_confirmed: bool
    notice_version: int
    notice_hash: str
    policy_version: int
    channel: ConsentChannel
    locale: Language
    subject_kind: SubjectKind = SubjectKind.ANON
    id: UUID | None = None
    created_at: datetime | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if self.granted and not self.age_confirmed:
            raise DomainValidationError("a granted permission needs the age confirmation")
        for name in ("purpose_version", "notice_version", "policy_version"):
            if getattr(self, name) < 1:
                raise DomainValidationError(f"{name} must be >= 1, got {getattr(self, name)}")
        if not _SHA256_HEX.fullmatch(self.notice_hash):
            raise DomainValidationError("notice_hash is not a SHA-256 in lowercase hex")


def is_current(latest: ConsentEvent | None, purpose_version: int) -> bool:
    """Whether the latest event of a subject and purpose is a "yes" to the version in force.

    A withdrawal, a refusal or a "yes" to another version all mean the profile is not used.
    """
    return latest is not None and latest.granted and latest.purpose_version == purpose_version
