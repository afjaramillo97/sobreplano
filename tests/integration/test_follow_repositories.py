"""Integration: what an account follows, the catalog's changes, and the emails claimed."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from factories import add_auth_user, add_project
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from sobreplano.domain import alerts
from sobreplano.domain.alerts import (
    AlertFrequency,
    AlertPreferences,
    PauseReason,
    Review,
    SavedSearch,
    SendKind,
)
from sobreplano.domain.catalog import Developer, Municipality, Project, SaleStatus, UnitType
from sobreplano.domain.changes import Change, ChangeKind, HoldReason, ProjectState, UnitState
from sobreplano.domain.errors import AccountLimitError
from sobreplano.domain.listings import ProjectStatus, PublicationStatus
from sobreplano.domain.search import SearchCriteria
from sobreplano.infrastructure.db.account_repository import SqlAccountRepository
from sobreplano.infrastructure.db.catalog_change_repository import (
    SqlAlertSendRepository,
    SqlCatalogChangeRepository,
)
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.follow_repository import (
    SqlAlertPreferencesRepository,
    SqlFollowRepository,
    SqlSavedSearchRepository,
)
from sobreplano.infrastructure.db.models import (
    AlertPreferencesRow,
    AlertSendRow,
    FollowedProjectRow,
    SavedSearchMatchRow,
    SavedSearchRow,
)

pytestmark = pytest.mark.integration

LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)
DAY = date(2026, 12, 24)


def add_account(session: Session, email: str | None = None) -> UUID:
    user_id = add_auth_user(session, email=email)
    SqlAccountRepository(session).add(user_id, "Ana")
    return user_id


@pytest.fixture
def user(session: Session) -> UUID:
    return add_account(session)


def search(user_id: UUID, name: str = "VIS en Bello") -> SavedSearch:
    criteria = SearchCriteria(municipalities=(Municipality.BELLO,), vis=True, price_max=250_000_000)
    return SavedSearch(uuid4(), user_id, name, criteria)


def change(project: Project, developer: Developer, **values: object) -> Change:
    fields: dict[str, object] = {
        "project_id": project.id,
        "slug": project.slug,
        "project": project.name,
        "developer_slug": developer.slug,
        "day": DAY,
        "kind": ChangeKind.WITHDRAWN,
    }
    return Change(**{**fields, **values})  # pyright: ignore[reportArgumentType]


# --- Follows ---------------------------------------------------------------------------------


def test_follow_and_unfollow(session: Session, user: UUID, project: Project) -> None:
    follows = SqlFollowRepository(session)
    assert follows.follow(user, project.slug)
    assert follows.follow(user, project.slug)  # again: the same
    assert list(follows.followed(user)) == [project.id]
    assert not follows.follow(user, "no-existe")
    follows.unfollow(user, project.slug)
    follows.unfollow(user, project.slug)
    assert follows.followed(user) == {}


def test_an_account_follows_so_many_projects(
    session: Session,
    user: UUID,
    catalog: SqlCatalogRepository,
    developer: Developer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sobreplano.infrastructure.db.follow_repository.MAX_FOLLOWED_PROJECTS", 2)
    follows = SqlFollowRepository(session)
    one, two, three = (add_project(catalog, developer, f"P{i}") for i in range(3))
    follows.follow(user, one.slug)
    follows.follow(user, two.slug)
    with pytest.raises(AccountLimitError):
        follows.follow(user, three.slug)
    assert follows.follow(user, one.slug)  # one it already follows is no new one
    assert follows.follow(add_account(session), three.slug)


# --- Searches --------------------------------------------------------------------------------


def test_a_search_comes_back_as_it_was_and_tells_each_project_once(
    session: Session, user: UUID, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    searches = SqlSavedSearchRepository(session)
    there, new = add_project(catalog, developer, "A"), add_project(catalog, developer, "B")
    saved = searches.add(search(user), [there.id])
    assert saved.created_at is not None
    assert searches.of(user) == [saved]
    assert searches.every().count(saved) == 1

    searches.add_match(saved.id, new.id)
    searches.add_match(saved.id, new.id)
    searches.add_match(saved.id, there.id)  # it was there when saved: still not news
    assert searches.matches()[saved.id] == {there.id: True, new.id: False}
    for project in (there, new):
        searches.forget_known(saved.id, project.id)
    assert searches.matches()[saved.id] == {new.id: False}
    assert searches.found_since(user, LONG_AGO) == [(saved.id, new.id)]
    assert searches.found_since(add_account(session), LONG_AGO) == []
    slug, when = searches.latest_found(user)[saved.id]
    assert (slug, when.tzinfo is not None) == (new.slug, True)
    assert searches.latest_found(add_account(session)) == {}

    assert not searches.delete(add_account(session), saved.id)
    assert searches.delete(user, saved.id)
    assert searches.of(user) == []


def test_an_account_keeps_ten_searches(session: Session, user: UUID) -> None:
    searches = SqlSavedSearchRepository(session)
    for number in range(alerts.MAX_SAVED_SEARCHES):
        searches.add(search(user, f"Búsqueda {number}"), [])
    with pytest.raises(AccountLimitError):
        searches.add(search(user), [])


# --- Preferences -----------------------------------------------------------------------------


def test_preferences_are_saved_and_a_complaint_stops_them(session: Session) -> None:
    email = f"{uuid4().hex}@example.com"
    user = add_account(session, email)
    repository = SqlAlertPreferencesRepository(session)
    assert repository.get(user) is None
    weekly = AlertPreferences(subsidy=True, frequency=AlertFrequency.WEEKLY)
    repository.save(user, weekly)
    assert repository.get(user) == weekly

    assert repository.pause(email.upper(), PauseReason.COMPLAINT)
    assert repository.pause(email, PauseReason.BOUNCE)  # the complaint stays
    paused = repository.get(user)
    assert paused is not None and paused.paused_reason is PauseReason.COMPLAINT
    assert paused.subsidy
    assert not repository.pause("nadie@example.com", PauseReason.BOUNCE)


# --- Photos and changes ----------------------------------------------------------------------


def test_a_photo_comes_back_as_it_was(
    session: Session, project: Project, unit_type: UnitType, developer: Developer
) -> None:
    changes = SqlCatalogChangeRepository(session)
    unit = UnitState(
        unit_type.id,
        unit_type.name,
        unit_type.private_area_m2,
        PublicationStatus.CURRENT,
        310_000_000,
        DAY,
        told_price_cop=300_000_000,
        refused_price_cop=1,
    )
    photo = ProjectState(
        project_id=project.id,
        slug=project.slug,
        name=project.name,
        developer_slug=developer.slug,
        day=DAY,
        status=ProjectStatus.CURRENT,
        sale_status=SaleStatus.LAUNCH,
        from_price_cop=None,
        from_priced_on=None,
        units=(unit,),
        awaiting_price=True,
        told_gone=ProjectStatus.SOLD_OUT,
    )
    changes.save_photos([photo])
    assert changes.photos()[project.id] == photo
    later = replace(photo, day=DAY + timedelta(days=1), units=())
    changes.save_photos([later])
    assert changes.photos()[project.id] == later


def test_a_held_change_is_available_only_once_released(
    session: Session, project: Project, unit_type: UnitType, developer: Developer
) -> None:
    repository = SqlCatalogChangeRepository(session)

    def mine(since: datetime = LONG_AGO) -> list[ChangeKind]:
        found = repository.available_since(since)
        return [s.change.kind for s in found if s.change.project_id == project.id]

    price = change(
        project,
        developer,
        kind=ChangeKind.PRICE_DOWN,
        unit_id=unit_type.id,
        unit=unit_type.name,
        area_m2=unit_type.private_area_m2,
        old_price_cop=400_000_000,
        new_price_cop=100_000_000,
        held=HoldReason.BIG_MOVE,
    )
    launch = change(project, developer, kind=ChangeKind.ON_SALE)
    repository.add([price, launch])
    assert mine() == [ChangeKind.ON_SALE]
    assert mine(datetime.now(UTC) + timedelta(days=1)) == []
    [held] = [s for s in repository.held() if s.change.project_id == project.id]
    assert held.change == price
    assert held.available_at is None
    assert repository.latest([project.id])[project.id].change == launch

    repository.review(held.id, Review.RELEASED)
    assert set(mine()) == {ChangeKind.ON_SALE, ChangeKind.PRICE_DOWN}
    assert held.id not in [s.id for s in repository.held()]


def test_a_change_is_stored_once_a_day_and_never_edited(
    session: Session, project: Project, developer: Developer
) -> None:
    repository = SqlCatalogChangeRepository(session)
    repository.add([change(project, developer, held=HoldReason.MANY_LEAVING)])
    with pytest.raises(IntegrityError), session.begin_nested():
        repository.add([change(project, developer)])
    [held] = [s for s in repository.held() if s.change.project_id == project.id]
    for statement in (
        "UPDATE project_changes SET kind = 'back' WHERE id = :id",
        "UPDATE project_changes SET held = NULL WHERE id = :id",
        "UPDATE project_changes SET review = 'released', reviewed_at = now(), kind = 'back'"
        " WHERE id = :id",
        "DELETE FROM project_changes WHERE id = :id",
    ):
        with pytest.raises(DBAPIError, match="append-only"), session.begin_nested():
            session.execute(text(statement), {"id": held.id})
    repository.review(held.id, Review.DISCARDED)
    with pytest.raises(DBAPIError, match="append-only"), session.begin_nested():
        repository.review(held.id, Review.RELEASED)


# --- Emails ----------------------------------------------------------------------------------


def test_an_email_is_claimed_once(session: Session, user: UUID) -> None:
    sends = SqlAlertSendRepository(session)
    until = datetime(2026, 12, 24, 13, 23, tzinfo=UTC)
    assert sends.covered_until(user) is None
    assert sends.claim(user, SendKind.CHANGES, "2026-12-24", until)
    assert not sends.claim(user, SendKind.CHANGES, "2026-12-24", until)
    assert sends.claim(user, SendKind.NEWS, "2027-01-04-wage", until + timedelta(days=9))
    assert sends.claim(user, SendKind.CHANGES, "2026-12-26", until + timedelta(days=2))
    assert sends.covered_until(user) == until + timedelta(days=2)


def test_deleting_the_account_deletes_all_of_it(
    session: Session, user: UUID, project: Project
) -> None:
    SqlFollowRepository(session).follow(user, project.slug)
    SqlSavedSearchRepository(session).add(search(user), [project.id])
    SqlAlertPreferencesRepository(session).save(user, AlertPreferences())
    SqlAlertSendRepository(session).claim(user, SendKind.CHANGES, "2026-12-24", LONG_AGO)
    session.flush()
    SqlAccountRepository(session).delete(user)
    for row in (FollowedProjectRow, SavedSearchRow, AlertPreferencesRow, AlertSendRow):
        left = session.scalar(select(func.count()).select_from(row).where(row.user_id == user))
        assert left == 0, row.__tablename__
    matches = select(func.count()).where(SavedSearchMatchRow.project_id == project.id)
    assert session.scalar(matches) == 0
