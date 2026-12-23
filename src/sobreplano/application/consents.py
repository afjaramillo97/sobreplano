"""Use cases of the permissions: record a consent event, and decide whether a turn may use the
profile a message brought (SPEC 15b).

The server checks the permission before every use: the proof must be on the controller's side,
not only in the browser.
"""

from dataclasses import dataclass
from uuid import UUID

from sobreplano.domain.consent import ADVISOR_PROFILE, ConsentEvent, SubjectKind, is_current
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
class TurnProfile:
    """The profile a turn may use (None when it may not) and what to tell the client."""

    profile: SubsidyProfile | None
    status: ProfileStatus


def profile_for_turn(
    consents: ConsentRepository, profile: SubsidyProfile | None, subject_ref: UUID | None
) -> TurnProfile:
    """The profile, if its subject's latest advisor_profile event is a yes to the active version.

    Without a profile (or its subject) the status is not_sent; with a withdrawn permission,
    a refusal or a yes to another version it is consent_missing, and the turn runs without
    the profile rather than being refused.
    """
    if profile is None or subject_ref is None:
        return TurnProfile(None, ProfileStatus.NOT_SENT)
    purpose = consents.active_purpose(ADVISOR_PROFILE)
    latest = consents.latest(SubjectKind.ANON, subject_ref, ADVISOR_PROFILE)
    if purpose is None or not is_current(latest, purpose.version):
        return TurnProfile(None, ProfileStatus.CONSENT_MISSING)
    return TurnProfile(profile, ProfileStatus.USED)
