"""Use cases of what an account keeps (SPEC 17b, part B): simulation, profile, permissions.

None of them commits. The person always comes from a verified token.
"""

from dataclasses import dataclass
from uuid import UUID

from sobreplano.application.consents import GiveAccountPermission, has_permission, withdraw
from sobreplano.domain.account_data import Saved, Simulation
from sobreplano.domain.consent import ACCOUNT_SYNC, ConsentEvent
from sobreplano.domain.errors import PermissionRequiredError
from sobreplano.domain.ports import AccountDataRepository, ConsentRepository
from sobreplano.domain.subsidy import SubsidyProfile


@dataclass(frozen=True)
class KeepInAccount:
    """Saves the simulation or the profile, only with the `account_sync` permission in force."""

    data: AccountDataRepository
    consents: ConsentRepository

    def simulation(self, user_id: UUID, simulation: Simulation) -> Saved[Simulation]:
        """Save it over the one before.

        Raises:
            PermissionRequiredError: without the permission; nothing is written.
        """
        self._require(user_id)
        return self.data.save_simulation(user_id, simulation)

    def profile(self, user_id: UUID, profile: SubsidyProfile) -> Saved[SubsidyProfile]:
        """Save it over the one before. It does not let the advisor use it.

        Raises:
            PermissionRequiredError: without the permission; nothing is written.
        """
        self._require(user_id)
        return self.data.save_profile(user_id, profile)

    def _require(self, user_id: UUID) -> None:
        # Locked first: a withdrawal at the same time must find what this writes, or stop it.
        self.data.lock(user_id)
        if not has_permission(self.consents, user_id, ACCOUNT_SYNC):
            raise PermissionRequiredError("account_sync permission required")


@dataclass(frozen=True)
class ChangeAccountPermission:
    """Gives or withdraws a permission of the account other than the account itself."""

    data: AccountDataRepository
    consents: ConsentRepository

    def give(self, user_id: UUID, answer: ConsentEvent) -> ConsentEvent:
        """Record the yes, or return the one in force.

        Raises:
            ConsentRejectedError: if the answer is not to the notice in force.
            DomainValidationError: if the account has no age confirmed.
        """
        self.data.lock(user_id)
        return GiveAccountPermission(self.consents)(user_id, answer)

    def withdraw(self, user_id: UUID, purpose: str) -> None:
        """Withdraw it, if it was given. Without `account_sync` nothing it covered stays."""
        self.data.lock(user_id)
        withdraw(self.consents, user_id, purpose)
        if purpose == ACCOUNT_SYNC:
            self.data.delete_simulation(user_id)
            self.data.delete_profile(user_id)
