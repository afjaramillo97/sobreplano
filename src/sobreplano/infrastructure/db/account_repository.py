"""SQL storage of the accounts, and of the Supabase Auth users behind them (SPEC 17a).

auth.users has no model: its schema belongs to Supabase, so it is read and deleted with plain SQL,
naming only the columns needed. The API holds no Supabase key: the database role is enough.
"""

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, func, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.accounts import Account, AuthUser, SignInMethod
from sobreplano.infrastructure.db.models import AccountRow

_USER = text(
    """
    SELECT u.id, u.email, u.created_at,
        ARRAY(SELECT i.provider FROM auth.identities i
              WHERE i.user_id = u.id ORDER BY i.created_at, i.provider) AS providers
    FROM auth.users u WHERE u.id = :id
    """
)
# Everything Supabase Auth keeps that is about the person; never a hash, a token or a key.
_STORED_USER = text(
    """
    SELECT email, created_at, updated_at, email_confirmed_at, last_sign_in_at,
        raw_user_meta_data AS profile
    FROM auth.users WHERE id = :id
    """
)
_STORED_IDENTITIES = text(
    """
    SELECT provider, identity_data AS data, created_at, updated_at, last_sign_in_at
    FROM auth.identities WHERE user_id = :id ORDER BY created_at, provider
    """
)
_STORED_SESSIONS = text(
    """
    SELECT created_at, refreshed_at, user_agent, host(ip) AS ip
    FROM auth.sessions WHERE user_id = :id ORDER BY created_at
    """
)
# Every table with a key to accounts, as the person downloads it: with slugs instead of our ids.
# A test fails if one is missing here.
_STORED_DATA = {
    "followed_projects": text(
        """
        SELECT p.slug, p.name, f.created_at AS followed_at
        FROM followed_projects f JOIN projects p ON p.id = f.project_id
        WHERE f.user_id = :id ORDER BY f.created_at, p.slug
        """
    ),
    "saved_searches": text(
        """
        SELECT s.name, s.criteria, s.created_at,
            ARRAY(SELECT p.slug FROM saved_search_matches m JOIN projects p ON p.id = m.project_id
                  WHERE m.search_id = s.id ORDER BY p.slug) AS projects_found
        FROM saved_searches s WHERE s.user_id = :id ORDER BY s.created_at, s.id
        """
    ),
    "alert_preferences": text(
        """
        SELECT projects, searches, subsidy, wage, frequency, paused_reason, resumed_at,
            created_at, updated_at
        FROM alert_preferences WHERE user_id = :id
        """
    ),
    "alert_sends": text(
        """
        SELECT kind, reference, created_at AS sent_at
        FROM alert_sends WHERE user_id = :id ORDER BY created_at, reference
        """
    ),
    "account_profiles": text(
        """
        SELECT income_bracket, caja, created_at, updated_at
        FROM account_profiles WHERE user_id = :id
        """
    ),
    "account_finances": text(
        """
        SELECT income_cop, savings_cop, vis, months_to_delivery, rate_ea_pct, years,
            down_payment_pct, created_at, updated_at
        FROM account_finances WHERE user_id = :id
        """
    ),
    "advisor_notes": text(
        """
        SELECT text, answered_on, projects, created_at AS saved_at
        FROM advisor_notes WHERE user_id = :id ORDER BY created_at, id
        """
    ),
}
_DELETE_UNFINISHED = text(
    """
    DELETE FROM auth.users u
    WHERE u.created_at < :before
        AND NOT EXISTS (SELECT 1 FROM public.accounts a WHERE a.user_id = u.id)
    """
)


class SqlAccountRepository:
    """AccountRepository in the caller's session. Flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def user(self, user_id: UUID) -> AuthUser | None:
        """The Supabase Auth user, or None once deleted (its token may still be valid)."""
        row = self._session.execute(_USER, {"id": user_id}).one_or_none()
        if row is None:
            return None
        known = set(SignInMethod)
        methods = tuple(SignInMethod(name) for name in row.providers if name in known)
        return AuthUser(row.id, row.email or "", methods, row.created_at)

    def get(self, user_id: UUID) -> Account | None:
        """The account, or None if the person has not finished the last screen."""
        row = self._session.get(AccountRow, user_id, populate_existing=True)
        return None if row is None else _account(row)

    def add(self, user_id: UUID, display_name: str) -> bool:
        """Create the account; False, changing nothing, if it already existed.

        Raises:
            sqlalchemy.exc.IntegrityError: if the user does not exist.
        """
        created = self._session.execute(
            insert(AccountRow)
            .values(user_id=user_id, display_name=display_name)
            # Two "create my account" at once: the second waits, then finds it.
            .on_conflict_do_nothing(index_elements=["user_id"])
            .returning(AccountRow.user_id)
        )
        return created.first() is not None

    def rename(self, user_id: UUID, display_name: str) -> Account | None:
        """Change the name; None if there is no account."""
        self._session.execute(
            update(AccountRow)
            .where(AccountRow.user_id == user_id)
            .values(display_name=display_name, updated_at=func.now())
        )
        return self.get(user_id)

    def drop_other_access(self, user_id: UUID, keep_session: UUID | None) -> None:
        """Clear the user's password and close every session but keep_session.

        Whoever registered this email before its owner may have left a password that works
        once the owner confirms the email (docs/accounts.md, check 5). Nobody uses one here.
        """
        self._session.execute(
            text("UPDATE auth.users SET encrypted_password = NULL WHERE id = :id"), {"id": user_id}
        )
        self._session.execute(
            text("DELETE FROM auth.sessions WHERE user_id = :id AND id IS DISTINCT FROM :keep"),
            {"id": user_id, "keep": keep_session},
        )

    def stored_identity(self, user_id: UUID) -> dict[str, Any]:
        """What Supabase Auth keeps of the person, for their download: user, identities, sessions.

        Empty if the user no longer exists.
        """
        user = self._session.execute(_STORED_USER, {"id": user_id}).mappings().one_or_none()
        if user is None:
            return {}
        identities = self._session.execute(_STORED_IDENTITIES, {"id": user_id}).mappings()
        sessions = self._session.execute(_STORED_SESSIONS, {"id": user_id}).mappings()
        return {
            "user": dict(user),
            "identities": [dict(row) for row in identities],
            "sessions": [dict(row) for row in sessions],
        }

    def stored_data(self, user_id: UUID) -> dict[str, list[dict[str, Any]]]:
        """What the account saved and was sent, by table, for its download."""
        return {
            table: [dict(row) for row in self._session.execute(query, {"id": user_id}).mappings()]
            for table, query in _STORED_DATA.items()
        }

    def delete(self, user_id: UUID) -> None:
        """Delete the user; its identities, sessions and account go in cascade."""
        self._session.execute(text("DELETE FROM auth.users WHERE id = :id"), {"id": user_id})

    def delete_unfinished(self, before: datetime) -> int:
        """Delete the users created before `before` who have no account; how many they were."""
        result = cast(
            CursorResult[Any], self._session.execute(_DELETE_UNFINISHED, {"before": before})
        )
        return result.rowcount


def _account(row: AccountRow) -> Account:
    return Account(row.user_id, row.display_name, row.created_at, row.updated_at)
