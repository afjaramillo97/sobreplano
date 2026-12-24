"""SQL storage of what an account follows: projects, searches and preferences (SPEC 17b).

None of the repositories here commits.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from sobreplano.domain.alerts import (
    MAX_FOLLOWED_PROJECTS,
    MAX_SAVED_SEARCHES,
    AlertPreferences,
    PauseReason,
    SavedSearch,
)
from sobreplano.domain.errors import AccountLimitError
from sobreplano.domain.search import SearchCriteria
from sobreplano.infrastructure.db.models import (
    AccountRow,
    AlertPreferencesRow,
    FollowedProjectRow,
    ProjectRow,
    SavedSearchMatchRow,
    SavedSearchRow,
)

_CRITERIA = TypeAdapter(SearchCriteria)
_USER_OF_EMAIL = text(
    "SELECT u.id FROM auth.users u JOIN public.accounts a ON a.user_id = u.id"
    " WHERE lower(u.email) = lower(:email)"
)


def _lock_account(session: Session, user_id: UUID) -> None:
    """Make two requests of one account wait for each other, so that neither passes a limit."""
    session.execute(
        select(AccountRow.user_id).where(AccountRow.user_id == user_id).with_for_update()
    )


class SqlFollowRepository:
    """FollowRepository in the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def follow(self, user_id: UUID, slug: str) -> bool:
        """Follow the project; following it again changes nothing. False: no such project.

        Raises:
            AccountLimitError: if the account already follows MAX_FOLLOWED_PROJECTS others.
        """
        project_id = self._session.scalar(select(ProjectRow.id).where(ProjectRow.slug == slug))
        if project_id is None:
            return False
        _lock_account(self._session, user_id)
        followed = self.followed(user_id)
        if project_id in followed:
            return True
        if len(followed) >= MAX_FOLLOWED_PROJECTS:
            raise AccountLimitError(f"an account follows at most {MAX_FOLLOWED_PROJECTS} projects")
        self._session.execute(
            insert(FollowedProjectRow).values(user_id=user_id, project_id=project_id)
        )
        return True

    def unfollow(self, user_id: UUID, slug: str) -> None:
        """Stop following the project, if it was followed."""
        self._session.execute(
            delete(FollowedProjectRow).where(
                FollowedProjectRow.user_id == user_id,
                FollowedProjectRow.project_id.in_(
                    select(ProjectRow.id).where(ProjectRow.slug == slug)
                ),
            )
        )

    def followed(self, user_id: UUID) -> dict[UUID, datetime]:
        """Each followed project and since when, the last one first."""
        rows = self._session.execute(
            select(FollowedProjectRow.project_id, FollowedProjectRow.created_at)
            .where(FollowedProjectRow.user_id == user_id)
            .order_by(FollowedProjectRow.created_at.desc(), FollowedProjectRow.project_id)
        )
        return {project_id: since for project_id, since in rows}

    def slugs(self, project_ids: Sequence[UUID]) -> dict[UUID, str]:
        """The slug of each of these projects."""
        rows = self._session.execute(
            select(ProjectRow.id, ProjectRow.slug).where(ProjectRow.id.in_(project_ids))
        )
        return {project_id: slug for project_id, slug in rows}


class SqlSavedSearchRepository:
    """SavedSearchRepository in the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, search: SavedSearch, known: Sequence[UUID]) -> SavedSearch:
        """Save the search with the projects it already finds, which are never told.

        Raises:
            AccountLimitError: if the account already has MAX_SAVED_SEARCHES.
        """
        _lock_account(self._session, search.user_id)
        saved = self._session.scalar(
            select(func.count())
            .select_from(SavedSearchRow)
            .where(SavedSearchRow.user_id == search.user_id)
        )
        if (saved or 0) >= MAX_SAVED_SEARCHES:
            raise AccountLimitError(f"an account keeps at most {MAX_SAVED_SEARCHES} searches")
        row = SavedSearchRow(
            id=search.id,
            user_id=search.user_id,
            name=search.name,
            criteria=_criteria_json(search.criteria),
        )
        self._session.add(row)
        self._session.flush()
        if known:
            self._session.execute(
                insert(SavedSearchMatchRow),
                [{"search_id": search.id, "project_id": p, "known": True} for p in known],
            )
        return _search(row)

    def delete(self, user_id: UUID, search_id: UUID) -> bool:
        """Delete the search; False if that account has no such search."""
        deleted = self._session.execute(
            delete(SavedSearchRow)
            .where(SavedSearchRow.id == search_id, SavedSearchRow.user_id == user_id)
            .returning(SavedSearchRow.id)
        )
        return deleted.first() is not None

    def of(self, user_id: UUID) -> list[SavedSearch]:
        """The searches of an account, the last one first."""
        rows = self._session.scalars(
            select(SavedSearchRow)
            .where(SavedSearchRow.user_id == user_id)
            .order_by(SavedSearchRow.created_at.desc(), SavedSearchRow.id)
        )
        return [_search(row) for row in rows]

    def every(self) -> list[SavedSearch]:
        """The searches of every account."""
        return [
            _search(row)
            for row in self._session.scalars(select(SavedSearchRow).order_by(SavedSearchRow.id))
        ]

    def matches(self) -> dict[UUID, dict[UUID, bool]]:
        """The projects each search has found so far, and whether it was saved with them."""
        found: dict[UUID, dict[UUID, bool]] = defaultdict(dict)
        for search_id, project_id, known in self._session.execute(
            select(
                SavedSearchMatchRow.search_id,
                SavedSearchMatchRow.project_id,
                SavedSearchMatchRow.known,
            )
        ):
            found[search_id][project_id] = known
        return dict(found)

    def forget_known(self, search_id: UUID, project_id: UUID) -> None:
        """Forget a project the search was saved with, so its return is told; never a told one."""
        self._session.execute(
            delete(SavedSearchMatchRow).where(
                SavedSearchMatchRow.search_id == search_id,
                SavedSearchMatchRow.project_id == project_id,
                SavedSearchMatchRow.known.is_(True),
            )
        )

    def add_match(self, search_id: UUID, project_id: UUID) -> None:
        """Record a project the search has just started to find; once per search."""
        self._session.execute(
            insert(SavedSearchMatchRow)
            .values(search_id=search_id, project_id=project_id, known=False)
            .on_conflict_do_nothing()
        )

    def found_since(self, user_id: UUID, since: datetime) -> list[tuple[UUID, UUID]]:
        """(search, project) pairs found after a moment, oldest first."""
        rows = self._session.execute(
            select(SavedSearchMatchRow.search_id, SavedSearchMatchRow.project_id)
            .join(SavedSearchRow, SavedSearchRow.id == SavedSearchMatchRow.search_id)
            .where(
                SavedSearchRow.user_id == user_id,
                SavedSearchMatchRow.known.is_(False),
                SavedSearchMatchRow.created_at > since,
            )
            .order_by(SavedSearchMatchRow.created_at, SavedSearchMatchRow.project_id)
        )
        return [(search_id, project_id) for search_id, project_id in rows]

    def latest_found(self, user_id: UUID) -> dict[UUID, tuple[str, datetime]]:
        """The newest project each search has found since it was saved: its slug, and when."""
        rows = self._session.execute(
            select(SavedSearchMatchRow.search_id, ProjectRow.slug, SavedSearchMatchRow.created_at)
            .join(SavedSearchRow, SavedSearchRow.id == SavedSearchMatchRow.search_id)
            .join(ProjectRow, ProjectRow.id == SavedSearchMatchRow.project_id)
            .where(SavedSearchRow.user_id == user_id, SavedSearchMatchRow.known.is_(False))
            .distinct(SavedSearchMatchRow.search_id)
            .order_by(
                SavedSearchMatchRow.search_id,
                SavedSearchMatchRow.created_at.desc(),
                ProjectRow.slug,
            )
        )
        return {search_id: (slug, when) for search_id, slug, when in rows}


class SqlAlertPreferencesRepository:
    """AlertPreferencesRepository in the caller's session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user_id: UUID) -> AlertPreferences | None:
        """The preferences, or None if the account never chose any."""
        row = self._session.get(AlertPreferencesRow, user_id, populate_existing=True)
        if row is None:
            return None
        return AlertPreferences(
            projects=row.projects,
            searches=row.searches,
            subsidy=row.subsidy,
            wage=row.wage,
            frequency=row.frequency,
            paused_reason=row.paused_reason,
            resumed_at=row.resumed_at,
        )

    def save(self, user_id: UUID, preferences: AlertPreferences) -> None:
        """Insert or replace the preferences."""
        values = asdict(preferences)
        self._session.execute(
            insert(AlertPreferencesRow)
            .values(user_id=user_id, **values)
            .on_conflict_do_update(
                index_elements=["user_id"], set_={**values, "updated_at": func.now()}
            )
        )

    def pause(self, email: str, reason: PauseReason) -> bool:
        """Stop the emails of the account behind an address; False if there is none."""
        user_id = self._session.scalar(_USER_OF_EMAIL, {"email": email})
        if user_id is None:
            return False
        current = self.get(user_id) or AlertPreferences()
        self.save(user_id, _paused(current, reason))
        return True


def _paused(preferences: AlertPreferences, reason: PauseReason) -> AlertPreferences:
    # A complaint outranks a bounce: the person said they do not want these emails.
    if preferences.paused_reason is PauseReason.COMPLAINT:
        return preferences
    return replace(preferences, paused_reason=reason)


def _criteria_json(criteria: SearchCriteria) -> dict[str, Any]:
    return _CRITERIA.dump_python(criteria.normalized(), mode="json", exclude_none=True)


def _search(row: SavedSearchRow) -> SavedSearch:
    return SavedSearch(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        criteria=_CRITERIA.validate_python(row.criteria),
        created_at=row.created_at,
    )
