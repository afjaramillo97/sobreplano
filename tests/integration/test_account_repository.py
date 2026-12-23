"""Integration: accounts over Supabase's auth schema, and the site's daily totals."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from factories import add_auth_session, add_auth_user
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sobreplano.domain.accounts import SignInMethod
from sobreplano.domain.events import SiteEventKind
from sobreplano.infrastructure.db.account_repository import SqlAccountRepository
from sobreplano.infrastructure.db.site_event_repository import SqlSiteEventRepository

pytestmark = pytest.mark.integration

DAY = date(2026, 12, 22)


@pytest.fixture
def accounts(session: Session) -> SqlAccountRepository:
    return SqlAccountRepository(session)


def exists(session: Session, table: str, user_id: UUID) -> bool:
    column = "id" if table == "auth.users" else "user_id"
    query = text(f"SELECT 1 FROM {table} WHERE {column} = :id")  # noqa: S608
    return session.execute(query, {"id": user_id}).first() is not None


def test_an_account_is_created_once(accounts: SqlAccountRepository, session: Session) -> None:
    user = add_auth_user(session)
    assert accounts.get(user) is None
    assert accounts.add(user, "Ana")
    assert not accounts.add(user, "Otra")
    account = accounts.get(user)
    assert account is not None and account.display_name == "Ana"


def test_an_account_needs_its_user(accounts: SqlAccountRepository, session: Session) -> None:
    with pytest.raises(IntegrityError), session.begin_nested():
        accounts.add(uuid4(), "Ana")


def test_the_user_brings_its_email_and_methods(
    accounts: SqlAccountRepository, session: Session
) -> None:
    user_id = add_auth_user(session, email="ana@example.com", providers=("google", "email"))
    user = accounts.user(user_id)
    assert user is not None and user.email == "ana@example.com"
    assert set(user.sign_in_methods) == {SignInMethod.GOOGLE, SignInMethod.EMAIL}
    assert accounts.user(uuid4()) is None


def test_rename(accounts: SqlAccountRepository, session: Session) -> None:
    user = add_auth_user(session)
    assert accounts.rename(user, "Ana") is None
    accounts.add(user, "Ana")
    renamed = accounts.rename(user, "Ana María")
    assert renamed is not None and renamed.display_name == "Ana María"


def test_other_access_is_dropped(accounts: SqlAccountRepository, session: Session) -> None:
    user, other = add_auth_user(session, password="hash"), add_auth_user(session, password="hash")  # noqa: S106
    mine, stranger = add_auth_session(session, user), add_auth_session(session, user)
    of_other = add_auth_session(session, other)
    accounts.drop_other_access(user, mine)
    left = set(session.scalars(text("SELECT id FROM auth.sessions")))
    assert {mine, of_other} <= left and stranger not in left
    passwords = session.execute(
        text("SELECT id, encrypted_password FROM auth.users WHERE id IN (:a, :b)"),
        {"a": user, "b": other},
    )
    assert {row.id: row.encrypted_password for row in passwords} == {user: None, other: "hash"}


def test_deleting_takes_everything_of_that_user_only(
    accounts: SqlAccountRepository, session: Session
) -> None:
    user, other = add_auth_user(session), add_auth_user(session)
    for each in (user, other):
        accounts.add(each, "Ana")
        add_auth_session(session, each)
    accounts.delete(user)
    for table in ("auth.users", "auth.identities", "auth.sessions", "accounts"):
        assert not exists(session, table, user), table
        assert exists(session, table, other), table


def test_only_old_users_without_an_account_are_unfinished(
    accounts: SqlAccountRepository, session: Session
) -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=25)
    abandoned = add_auth_user(session, created_at=old)
    finished = add_auth_user(session, created_at=old)
    accounts.add(finished, "Ana")
    recent = add_auth_user(session, created_at=now)
    assert accounts.delete_unfinished(now - timedelta(hours=24)) >= 1
    assert not exists(session, "auth.users", abandoned)
    assert exists(session, "auth.users", finished)
    assert exists(session, "auth.users", recent)


def test_the_stored_identity_has_the_data_and_no_secret(
    accounts: SqlAccountRepository, session: Session
) -> None:
    user = add_auth_user(session, email="ana@example.com", password="secret-hash")  # noqa: S106
    add_auth_session(session, user)
    stored = accounts.stored_identity(user)
    assert stored["user"]["email"] == "ana@example.com"
    assert len(stored["identities"]) == 1
    assert stored["sessions"][0]["ip"] == "203.0.113.7"
    assert "secret-hash" not in str(stored)
    assert accounts.stored_identity(uuid4()) == {}


def test_site_totals_add_up(session: Session) -> None:
    events = SqlSiteEventRepository(session)
    day = date(2099, 1, 1)
    for _ in range(2):
        events.count(SiteEventKind.AUTH_PROMPT, "header", day)
    events.count(SiteEventKind.SIGN_IN_METHOD, "google", day)
    rows = session.execute(
        text("SELECT kind, detail, count FROM site_events_daily WHERE day = :day ORDER BY kind"),
        {"day": day},
    )
    assert [tuple(row) for row in rows] == [
        ("auth_prompt", "header", 2),
        ("sign_in_method", "google", 1),
    ]


@pytest.mark.parametrize(
    ("kind", "detail"),
    [
        (SiteEventKind.AUTH_PROMPT, "ana@example.com"),
        (SiteEventKind.AUTH_PROMPT, "google"),
        (SiteEventKind.SIGN_IN_METHOD, "header"),
    ],
)
def test_a_detail_outside_the_list_is_refused(
    session: Session, kind: SiteEventKind, detail: str
) -> None:
    with pytest.raises(IntegrityError), session.begin_nested():
        SqlSiteEventRepository(session).count(kind, detail, DAY)
