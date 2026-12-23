"""Integration: /me on Supabase's own auth schema, with a verifier that knows the test's tokens."""

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from factories import add_auth_session, add_auth_user
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from sobreplano.application.consents import RecordConsent
from sobreplano.domain.accounts import Identity, SignInMethod
from sobreplano.domain.consent import ACCOUNT, ConsentChannel, ConsentEvent, SubjectKind
from sobreplano.domain.errors import IdentityUnavailableError, InvalidTokenError
from sobreplano.infrastructure.db.consent_repository import SqlConsentRepository
from sobreplano.infrastructure.settings import load_settings
from sobreplano.interface.api.auth import get_token_verifier
from sobreplano.interface.api.dependencies import get_session
from sobreplano.interface.api.main import create_app
from sobreplano.interface.api.rate_limit import limit_account, limit_consent

pytestmark = pytest.mark.integration

NOTICE = "a" * 64
ROUTES = [
    ("GET", "/me"),
    ("POST", "/me"),
    ("PATCH", "/me"),
    ("DELETE", "/me"),
    ("GET", "/me/export"),
]


class FakeVerifier:
    """Knows the identities the test signed in; any other token is bad."""

    def __init__(self) -> None:
        self.identities: dict[str, Identity] = {}
        self.down = False

    def verify(self, token: str) -> Identity:
        if self.down:
            raise IdentityUnavailableError("keys down")
        if token not in self.identities:
            raise InvalidTokenError("unknown")
        return self.identities[token]


@dataclass
class Person:
    id: UUID
    session_id: UUID
    headers: dict[str, str]
    email: str


class World:
    def __init__(self, session: Session, api: TestClient, verifier: FakeVerifier) -> None:
        self.session, self.api, self.verifier = session, api, verifier

    def sign_in(
        self,
        email: str | None = None,
        *,
        ago: timedelta = timedelta(0),
        password: str | None = None,
    ) -> Person:
        email = email or f"{uuid4().hex}@example.com"
        user = add_auth_user(self.session, email=email, password=password)
        session_id = add_auth_session(self.session, user)
        token = f"token-{user}"
        self.verifier.identities[token] = Identity(
            user, session_id, datetime.now(UTC) - ago, SignInMethod.EMAIL
        )
        return Person(user, session_id, {"Authorization": f"Bearer {token}"}, email)

    def open(self, person: Person, **changes: Any) -> Any:
        return self.api.post("/me", json=opening(**changes), headers=person.headers)

    def total(self, kind: str, detail: str) -> int:
        query = text(
            "SELECT coalesce(sum(count), 0) FROM site_events_daily WHERE kind = :k AND detail = :d"
        )
        return self.session.execute(query, {"k": kind, "d": detail}).scalar_one()

    def events(self, person: Person) -> list[tuple[str, bool]]:
        query = text(
            "SELECT subject_kind, granted FROM consent_events WHERE subject_ref = :id"
            " ORDER BY created_at"
        )
        return [(row[0], row[1]) for row in self.session.execute(query, {"id": person.id})]


def opening(**changes: Any) -> dict[str, Any]:
    return {
        "display_name": "Ana",
        "reason": "advisor_quota",
        "purpose_version": 1,
        "notice_version": 1,
        "notice_hash": NOTICE,
        "policy_version": 3,
        "granted": True,
        "age_confirmed": True,
        "locale": "es",
        **changes,
    }


@pytest.fixture
def world(session: Session) -> Iterator[World]:
    session.execute(
        text(
            "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on)"
            " VALUES ('account', 1, 'active', :hashes, current_date)"
            " ON CONFLICT (code, version) DO UPDATE SET notice_hashes = excluded.notice_hashes"
        ),
        {"hashes": json.dumps({"es": NOTICE, "en": "b" * 64})},
    )
    verifier = FakeVerifier()
    app = create_app(load_settings())
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    for limit in (limit_account, limit_consent):
        app.dependency_overrides[limit] = lambda: None
    with TestClient(app) as api:
        yield World(session, api, verifier)


# Who may enter


@pytest.mark.parametrize(("method", "path"), ROUTES)
@pytest.mark.parametrize("header", [None, "Bearer forged", "Basic abc", "Bearer ", "token"])
def test_without_a_good_token_every_route_is_401(
    world: World, method: str, path: str, header: str | None
) -> None:
    headers = {} if header is None else {"Authorization": header}
    response = world.api.request(method, path, headers=headers, json=opening())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_without_the_signing_keys_it_is_503(world: World) -> None:
    person = world.sign_in()
    world.verifier.down = True
    assert world.api.get("/me", headers=person.headers).status_code == 503


def test_without_a_supabase_url_it_is_503(world: World) -> None:
    app = world.api.app
    app.dependency_overrides[get_token_verifier] = lambda: None  # type: ignore[attr-defined]
    assert world.api.get("/me", headers={"Authorization": "Bearer x"}).status_code == 503


@pytest.mark.parametrize(("method", "path"), ROUTES[:3] + ROUTES[4:])
def test_a_token_that_outlived_its_user_is_401(world: World, method: str, path: str) -> None:
    person = world.sign_in()
    world.open(person)
    assert world.api.delete("/me", headers=person.headers).status_code == 200
    response = world.api.request(method, path, headers=person.headers, json=opening_for(method))
    assert response.status_code == 401


def opening_for(method: str) -> dict[str, Any] | None:
    return {"POST": opening(), "PATCH": {"display_name": "Ana"}}.get(method)


# Opening the account


def test_before_the_last_screen_there_is_no_account(world: World) -> None:
    person = world.sign_in()
    assert world.api.get("/me", headers=person.headers).status_code == 404
    rename = world.api.patch("/me", json={"display_name": "Ana"}, headers=person.headers)
    assert rename.status_code == 404


def test_opening_records_the_permission_and_the_totals(world: World) -> None:
    person = world.sign_in("ana@example.com")
    created, email = (
        world.total("account_created", "advisor_quota"),
        world.total("sign_in_method", "email"),
    )
    response = world.open(person, display_name="  Ana   María ")
    assert response.status_code == 201
    body = response.json()
    assert (body["id"], body["display_name"]) == (str(person.id), "Ana María")
    assert (body["email"], body["sign_in_methods"]) == ("ana@example.com", ["email"])
    (permission,) = body["permissions"]
    assert (permission["purpose_code"], permission["granted"]) == ("account", True)
    assert permission["policy_version"] == 3
    assert world.api.get("/me", headers=person.headers).json() == body
    assert world.events(person) == [("user", True)]
    assert world.total("account_created", "advisor_quota") == created + 1
    assert world.total("sign_in_method", "email") == email + 1


def test_opening_twice_changes_nothing(world: World) -> None:
    person = world.sign_in()
    first = world.open(person)
    created = world.total("account_created", "advisor_quota")
    other_device = add_auth_session(world.session, person.id)
    again = world.open(person, display_name="Otra")
    assert (again.status_code, again.json()) == (200, first.json())
    assert world.events(person) == [("user", True)]
    assert world.total("account_created", "advisor_quota") == created
    # Only the first time closes sessions: later ones are the person's other devices.
    left = world.session.scalars(
        text("SELECT id FROM auth.sessions WHERE user_id = :id"), {"id": person.id}
    )
    assert other_device in set(left)


def test_opening_locks_out_whoever_registered_the_email_first(world: World) -> None:
    person = world.sign_in(password="the attacker's")  # noqa: S106
    add_auth_session(world.session, person.id)
    world.open(person)
    row = world.session.execute(
        text(
            "SELECT encrypted_password, ARRAY(SELECT id FROM auth.sessions s"
            " WHERE s.user_id = u.id) AS sessions FROM auth.users u WHERE id = :id"
        ),
        {"id": person.id},
    ).one()
    assert (row.encrypted_password, row.sessions) == (None, [person.session_id])


@pytest.mark.parametrize(
    "changes",
    [
        {"display_name": "   "},
        {"display_name": "a" * 41},
        {"notice_hash": "0" * 64},
        {"purpose_version": 2},
        {"granted": False},
        {"age_confirmed": False},
        {"reason": "ana@example.com"},
        {"subject_ref": str(uuid4())},
        {"user_id": str(uuid4())},
    ],
)
def test_a_bad_opening_is_422_and_leaves_no_account(world: World, changes: dict[str, Any]) -> None:
    person = world.sign_in()
    assert world.open(person, **changes).status_code == 422
    assert world.api.get("/me", headers=person.headers).status_code == 404
    assert world.events(person) == []


def test_rename(world: World) -> None:
    person = world.sign_in()
    world.open(person)
    renamed = world.api.patch("/me", json={"display_name": " Anita "}, headers=person.headers)
    assert (renamed.status_code, renamed.json()["display_name"]) == (200, "Anita")
    bad = world.api.patch("/me", json={"display_name": ""}, headers=person.headers)
    assert bad.status_code == 422


# One person never reaches another


def test_nothing_of_another_person_is_read_or_changed(world: World) -> None:
    ana, luis = world.sign_in("ana@example.com"), world.sign_in("luis@example.com")
    world.open(ana, display_name="Ana")
    before = world.open(luis, display_name="Luis").json()

    ask = {"user_id": str(luis.id), "id": str(luis.id)}
    seen = [
        world.api.get("/me", params=ask, headers=ana.headers).text,
        world.api.get("/me/export", params=ask, headers=ana.headers).text,
        world.api.patch(
            "/me", params=ask, json={"display_name": "Ana 2"}, headers=ana.headers
        ).text,
        world.api.delete("/me", params=ask, headers=ana.headers).text,
    ]
    for answer in seen:
        assert str(luis.id) not in answer and "luis" not in answer.lower()
    assert world.api.get("/me", headers=luis.headers).json() == before


def test_an_anonymous_event_with_an_accounts_id_says_nothing_about_it(world: World) -> None:
    person = world.sign_in()
    before = world.open(person).json()
    consents = SqlConsentRepository(world.session)
    forged = ConsentEvent(
        subject_ref=person.id,
        purpose_code=ACCOUNT,
        purpose_version=1,
        granted=False,
        age_confirmed=False,
        notice_version=1,
        notice_hash=NOTICE,
        policy_version=3,
        channel=ConsentChannel.WEB,
        locale="es",
    )
    RecordConsent(consents)(forged)  # even if it got past POST /consents
    assert world.api.get("/me", headers=person.headers).json() == before
    latest = consents.latest(SubjectKind.USER, person.id, ACCOUNT)
    assert latest is not None and latest.granted


# Downloading and deleting


@pytest.mark.parametrize(("method", "path"), [("GET", "/me/export"), ("DELETE", "/me")])
def test_an_old_sign_in_must_be_repeated(world: World, method: str, path: str) -> None:
    person = world.sign_in(ago=timedelta(minutes=16))
    world.open(person)
    response = world.api.request(method, path, headers=person.headers)
    assert (response.status_code, response.json()) == (
        403,
        {"detail": "recent sign-in required"},
    )
    assert world.api.get("/me", headers=person.headers).status_code == 200


def test_the_download_has_everything_and_no_secret(world: World) -> None:
    person = world.sign_in("ana@example.com")
    world.open(person)
    response = world.api.get("/me/export", headers=person.headers)
    assert response.status_code == 200
    body = response.json()
    assert body["account"]["display_name"] == "Ana"
    assert body["identity"]["user"]["email"] == "ana@example.com"
    assert body["identity"]["identities"][0]["provider"] == "email"
    assert body["identity"]["sessions"][0]["ip"] == "203.0.113.7"
    assert body["permissions"][0]["notice_hash"] == NOTICE
    assert "password" not in response.text and "token" not in response.text


def test_deleting_leaves_only_the_record_of_the_permission(world: World) -> None:
    person = world.sign_in("ana@example.com")
    world.open(person)
    response = world.api.delete("/me", headers=person.headers)
    assert (response.status_code, response.json()["id"]) == (200, str(person.id))
    assert world.events(person) == [("user", True), ("user", False)]
    tables = world.session.execute(
        text(
            """
            SELECT table_schema, table_name, column_name FROM information_schema.columns
            WHERE table_schema IN ('auth', 'public')
                AND (column_name IN ('user_id', 'subject_ref')
                     OR (table_schema, table_name, column_name) = ('auth', 'users', 'id'))
            """
        )
    ).all()
    assert len(tables) > 5
    kept = {
        f"{schema}.{table}"
        for schema, table, column in tables
        if world.session.execute(
            text(f'SELECT 1 FROM {schema}."{table}" WHERE "{column}"::text = :id LIMIT 1'),  # noqa: S608
            {"id": str(person.id)},
        ).first()
    }
    assert kept == {"public.consent_events"}


def test_a_person_without_an_account_may_leave_too(world: World) -> None:
    person = world.sign_in()
    assert world.api.delete("/me", headers=person.headers).status_code == 200
    assert world.events(person) == []


def test_no_log_has_the_person(world: World, caplog: pytest.LogCaptureFixture) -> None:
    person = world.sign_in("ana.secreta@example.com")
    with caplog.at_level(logging.DEBUG):
        world.open(person, display_name="Ana Secreta")
        for method, path in ROUTES:
            world.api.request(method, path, headers=person.headers, json=opening_for(method))
    logged = caplog.text + " ".join(str(record.args) for record in caplog.records)
    for secret in (str(person.id), person.id.hex, person.email, "Ana Secreta", "token-"):
        assert secret not in logged
