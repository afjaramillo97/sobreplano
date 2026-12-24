"""Use cases of the accounts (SPEC 17a): open one, download what is kept, delete it.

None of them commits. The user always comes from a verified token, never from a body or a URL.
"""

from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID

from sobreplano.application.consents import RecordConsent
from sobreplano.domain.accounts import Account, AuthUser, Identity, PromptReason
from sobreplano.domain.consent import ACCOUNT, ALERTS, ConsentEvent, SubjectKind
from sobreplano.domain.errors import InvalidTokenError
from sobreplano.domain.events import SiteEventKind
from sobreplano.domain.ports import AccountRepository, ConsentRepository, SiteEventRepository


@dataclass(frozen=True)
class AccountView:
    """An account with its email, its ways in and its permissions, oldest first."""

    account: Account
    user: AuthUser
    permissions: list[ConsentEvent]


@dataclass(frozen=True)
class ReadAccount:
    """Reads the account of a token's user."""

    accounts: AccountRepository
    consents: ConsentRepository

    def __call__(self, user_id: UUID) -> AccountView | None:
        """The account, or None if the person has not finished the last screen.

        Raises:
            InvalidTokenError: if the user was deleted while its token was still valid.
        """
        user = self.accounts.user(user_id)
        if user is None:
            raise InvalidTokenError("the user is gone")
        account = self.accounts.get(user_id)
        if account is None:
            return None
        return AccountView(account, user, self.consents.events_of(SubjectKind.USER, user_id))


@dataclass(frozen=True)
class OpenAccount:
    """Creates the account of a person who finished the last screen."""

    accounts: AccountRepository
    consents: ConsentRepository
    events: SiteEventRepository

    def __call__(
        self,
        identity: Identity,
        display_name: str,
        permission: ConsentEvent,
        reason: PromptReason,
        today: date,
    ) -> bool:
        """Create the account with its permission; False, changing nothing, if it existed.

        It also clears any password and closes the other sessions: someone else may have
        registered this email first (docs/accounts.md, check 5).

        Raises:
            InvalidTokenError: if the user was deleted while its token was still valid.
            ConsentRejectedError: if the permission does not match the notice in force;
                nothing was written.
        """
        if self.accounts.user(identity.user_id) is None:
            raise InvalidTokenError("the user is gone")
        if self.accounts.get(identity.user_id) is not None:
            return False
        record = RecordConsent(self.consents)
        record.check(permission)
        if not self.accounts.add(identity.user_id, display_name):
            return False  # another request created it in between
        record(permission)
        self.accounts.drop_other_access(identity.user_id, identity.session_id)
        self.events.count(SiteEventKind.ACCOUNT_CREATED, reason, today)
        if identity.method is not None:
            self.events.count(SiteEventKind.SIGN_IN_METHOD, identity.method, today)
        return True


@dataclass(frozen=True)
class ExportAccount:
    """Everything Sobreplano keeps of a person, for "Descargar mis datos"."""

    accounts: AccountRepository
    consents: ConsentRepository

    def __call__(self, user_id: UUID) -> dict[str, Any]:
        """The account, what Supabase Auth keeps and the permissions; no hash, token or key.

        Raises:
            InvalidTokenError: if the user was deleted while its token was still valid.
        """
        identity = self.accounts.stored_identity(user_id)
        if not identity:
            raise InvalidTokenError("the user is gone")
        return {
            "account": self.accounts.get(user_id),
            "identity": identity,
            "permissions": self.consents.events_of(SubjectKind.USER, user_id),
            "saved": self.accounts.stored_data(user_id),
        }


@dataclass(frozen=True)
class DeleteAccount:
    """Deletes a person's account and user. Only the record of their permission stays."""

    accounts: AccountRepository
    consents: ConsentRepository

    def __call__(self, user_id: UUID) -> ConsentEvent | None:
        """Record the withdrawal and delete the user, with all that hangs from it.

        Returns the withdrawal, or None if there was no permission to withdraw (the last screen
        was never finished). It repeats the version the person had accepted, which may no longer
        be the one in force, so it does not go through RecordConsent.
        """
        self._withdraw(user_id, ALERTS)
        withdrawal = self._withdraw(user_id, ACCOUNT)
        self.accounts.delete(user_id)
        return withdrawal

    def _withdraw(self, user_id: UUID, purpose: str) -> ConsentEvent | None:
        given = self.consents.latest(SubjectKind.USER, user_id, purpose)
        if given is None or not given.granted:
            return None
        return self.consents.add(replace(given, id=None, created_at=None, granted=False))
