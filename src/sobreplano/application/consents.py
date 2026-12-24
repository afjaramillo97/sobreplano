"""Use cases of the permissions: record a consent event, and decide whether a turn may use the
profile a message brought (SPEC 15b).

The server checks the permission before every use: the proof must be on the controller's side,
not only in the browser.
"""

from dataclasses import dataclass, replace
from uuid import UUID

from sobreplano.domain.consent import (
    ACCOUNT,
    ADVISOR_PROFILE,
    ConsentEvent,
    SubjectKind,
    is_current,
)
from sobreplano.domain.errors import ConsentRejectedError
from sobreplano.domain.ports import ConsentRepository
from sobreplano.domain.subsidy import ProfileStatus, SubsidyProfile


@dataclass(frozen=True)
class RecordConsent:
    """Stores a consent event after checking it against the purpose in force. Flushes only."""

    consents: ConsentRepository

    def check(self, event: ConsentEvent) -> None:
        """Check, without writing anything, that event answers the notice in force.

        Raises:
            ConsentRejectedError: if the purpose has no active version, the event names
                another version, or its notice hash is not the one of that version in the
                event's language.
        """
        purpose = self.consents.active_purpose(event.purpose_code)
        if purpose is None or purpose.version != event.purpose_version:
            raise ConsentRejectedError(
                f"purpose {event.purpose_code} v{event.purpose_version} is not active"
            )
        if purpose.notice_hashes.get(event.locale) != event.notice_hash:
            raise ConsentRejectedError("the notice hash is not the published one")

    def __call__(self, event: ConsentEvent) -> ConsentEvent:
        """Store event and return it with its id and server time.

        Raises:
            ConsentRejectedError: as check.
        """
        self.check(event)
        return self.consents.add(event)


@dataclass(frozen=True)
class GiveAccountPermission:
    """Records an account's answer to a notice; the age is the one the account confirmed."""

    consents: ConsentRepository

    def __call__(self, user_id: UUID, answer: ConsentEvent) -> ConsentEvent:
        """Record the answer; the same one again writes nothing. Returns the one in force.

        Raises:
            ConsentRejectedError: if the answer is not to the notice in force.
            DomainValidationError: if it grants without an age confirmed in the account.
        """
        latest = self.consents.latest(SubjectKind.USER, user_id, answer.purpose_code)
        if latest is not None and (latest.granted, latest.purpose_version) == (
            answer.granted,
            answer.purpose_version,
        ):
            return latest
        opened = self.consents.latest(SubjectKind.USER, user_id, ACCOUNT)
        return RecordConsent(self.consents)(
            replace(answer, age_confirmed=opened is not None and opened.age_confirmed)
        )


def has_permission(consents: ConsentRepository, user_id: UUID, purpose_code: str) -> bool:
    """Whether the account's last answer is a yes to the notice in force."""
    purpose = consents.active_purpose(purpose_code)
    return purpose is not None and is_current(
        consents.latest(SubjectKind.USER, user_id, purpose_code), purpose.version
    )


def withdraw(consents: ConsentRepository, user_id: UUID, purpose_code: str) -> ConsentEvent | None:
    """Withdraw an account's permission; None, writing nothing, if there was none.

    It repeats the version the person had accepted, which may no longer be in force, so it does
    not go through RecordConsent.
    """
    given = consents.latest(SubjectKind.USER, user_id, purpose_code)
    if given is None or not given.granted:
        return None
    return consents.add(replace(given, id=None, created_at=None, granted=False))


@dataclass(frozen=True)
class TurnProfile:
    """The profile a turn may use (None when it may not) and what to tell the client."""

    profile: SubsidyProfile | None
    status: ProfileStatus


def profile_for_turn(
    consents: ConsentRepository,
    profile: SubsidyProfile | None,
    subject_ref: UUID | None,
    account: UUID | None = None,
) -> TurnProfile:
    """The profile, if its subject's latest advisor_profile event is a yes to the active version.

    With an account its last answer decides, on every device; until it has one, the permission
    given in this browser (subject_ref) still counts. Without a profile (or any subject) the
    status is not_sent; with a withdrawn permission, a refusal or a yes to another version it is
    consent_missing, and the turn runs without the profile rather than being refused.
    """
    if profile is None or (subject_ref is None and account is None):
        return TurnProfile(None, ProfileStatus.NOT_SENT)
    purpose = consents.active_purpose(ADVISOR_PROFILE)
    latest = None
    if account is not None:
        latest = consents.latest(SubjectKind.USER, account, ADVISOR_PROFILE)
    if latest is None and subject_ref is not None:
        latest = consents.latest(SubjectKind.ANON, subject_ref, ADVISOR_PROFILE)
    if purpose is None or not is_current(latest, purpose.version):
        return TurnProfile(None, ProfileStatus.CONSENT_MISSING)
    return TurnProfile(profile, ProfileStatus.USED)
