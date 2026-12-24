"""Unit tests for recording a consent and deciding whether a turn may use the profile."""

from dataclasses import replace
from datetime import date
from uuid import UUID, uuid4

import pytest

from sobreplano.application.consents import RecordConsent, profile_for_turn
from sobreplano.domain.consent import (
    ConsentChannel,
    ConsentEvent,
    ConsentPurpose,
    PurposeStatus,
    SubjectKind,
)
from sobreplano.domain.errors import ConsentRejectedError
from sobreplano.domain.subsidy import CajaOption, IncomeBracket, ProfileStatus, SubsidyProfile

ES = "a" * 64
EN = "b" * 64
PURPOSE = ConsentPurpose(
    "advisor_profile", 1, PurposeStatus.ACTIVE, {"es": ES, "en": EN}, date(2026, 12, 20)
)
PROFILE = SubsidyProfile(IncomeBracket.UP_TO_2, CajaOption.COMFAMA)


class FakeConsents:
    def __init__(self, purpose: ConsentPurpose | None = PURPOSE) -> None:
        self.purpose = purpose
        self.events: list[ConsentEvent] = []

    def active_purpose(self, code: str) -> ConsentPurpose | None:
        return self.purpose if self.purpose and self.purpose.code == code else None

    def add(self, event: ConsentEvent) -> ConsentEvent:
        stored = replace(event, id=uuid4())
        self.events.append(stored)
        return stored

    def latest(
        self, subject_kind: SubjectKind, subject_ref: UUID, purpose_code: str
    ) -> ConsentEvent | None:
        mine = [e for e in self.events_of(subject_kind, subject_ref)]
        return mine[-1] if mine else None

    def events_of(self, subject_kind: SubjectKind, subject_ref: UUID) -> list[ConsentEvent]:
        return [
            e for e in self.events if (e.subject_kind, e.subject_ref) == (subject_kind, subject_ref)
        ]


def event(subject: UUID | None = None, **changes: object) -> ConsentEvent:
    base = ConsentEvent(
        subject_ref=subject or uuid4(),
        purpose_code="advisor_profile",
        purpose_version=1,
        granted=True,
        age_confirmed=True,
        notice_version=1,
        notice_hash=ES,
        policy_version=1,
        channel=ConsentChannel.WEB,
        locale="es",
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def test_a_valid_event_is_stored() -> None:
    consents = FakeConsents()
    stored = RecordConsent(consents)(event())
    assert stored.id is not None and consents.events == [stored]


@pytest.mark.parametrize(
    "changes",
    [
        {"notice_hash": EN},  # the English hash on a Spanish event
        {"purpose_version": 2},
        {"purpose_code": "other"},
    ],
)
def test_a_mismatched_event_is_rejected(changes: dict[str, object]) -> None:
    consents = FakeConsents()
    with pytest.raises(ConsentRejectedError):
        RecordConsent(consents)(event(None, **changes))
    assert consents.events == []


def test_without_an_active_purpose_nothing_is_recorded() -> None:
    with pytest.raises(ConsentRejectedError):
        RecordConsent(FakeConsents(purpose=None))(event())


def test_profile_for_turn() -> None:
    consents = FakeConsents()
    subject = uuid4()
    assert profile_for_turn(consents, None, None).status is ProfileStatus.NOT_SENT
    assert profile_for_turn(consents, PROFILE, subject).status is ProfileStatus.CONSENT_MISSING
    consents.add(event(subject))
    assert profile_for_turn(consents, PROFILE, subject).profile == PROFILE
    consents.add(event(subject, granted=False, age_confirmed=False))
    missing = profile_for_turn(consents, PROFILE, subject)
    assert (missing.profile, missing.status) == (None, ProfileStatus.CONSENT_MISSING)


def test_a_yes_to_an_old_version_does_not_count() -> None:
    consents = FakeConsents()
    subject = uuid4()
    consents.add(event(subject))
    consents.purpose = replace(PURPOSE, version=2)
    assert profile_for_turn(consents, PROFILE, subject).status is ProfileStatus.CONSENT_MISSING


def test_with_an_account_its_last_answer_decides() -> None:
    consents = FakeConsents()
    browser, account = uuid4(), uuid4()
    used, missing = ProfileStatus.USED, ProfileStatus.CONSENT_MISSING
    assert profile_for_turn(consents, PROFILE, None, account).status is missing
    consents.add(event(browser))
    # The account never answered: what this browser allowed still counts, and only here.
    assert profile_for_turn(consents, PROFILE, browser, account).status is used
    assert profile_for_turn(consents, PROFILE, None, account).status is missing
    consents.add(event(account, subject_kind=SubjectKind.USER))
    assert profile_for_turn(consents, PROFILE, None, account).status is used
    consents.add(event(account, subject_kind=SubjectKind.USER, granted=False))
    # Withdrawn in the account: an old yes of the browser does not bring it back.
    assert profile_for_turn(consents, PROFILE, browser, account).status is missing
