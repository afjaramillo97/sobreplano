"""People who sign in, for the tests of the account's routes: a verifier that knows their tokens."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from factories import add_auth_session, add_auth_user
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session

from sobreplano.domain.accounts import Identity, SignInMethod
from sobreplano.domain.errors import IdentityUnavailableError, InvalidTokenError
from sobreplano.infrastructure.settings import load_settings
from sobreplano.interface.api.auth import get_token_verifier
from sobreplano.interface.api.dependencies import get_session
from sobreplano.interface.api.main import create_app
from sobreplano.interface.api.rate_limit import limit_account, limit_consent

NOTICE = "a" * 64
LINK_KEY = "a key only for the tests"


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


def put_in_force(session: Session, purpose: str, notice_hash: str, version: int = 1) -> None:
    """Leave one version of a purpose in force, with a notice of the tests, whatever was seeded."""
    session.execute(
        text("UPDATE consent_purposes SET status = 'retired' WHERE code = :code"),
        {"code": purpose},
    )
    session.execute(
        text(
            "INSERT INTO consent_purposes (code, version, status, notice_hashes, created_on)"
            " VALUES (:code, :version, 'active', :hashes, current_date)"
            " ON CONFLICT (code, version) DO UPDATE"
            " SET status = 'active', notice_hashes = excluded.notice_hashes"
        ),
        {
            "code": purpose,
            "version": version,
            "hashes": json.dumps({"es": notice_hash, "en": "b" * 64}),
        },
    )


@pytest.fixture
def world(session: Session) -> Iterator[World]:
    for purpose in ("account", "alerts", "account_sync", "advisor_profile"):
        put_in_force(session, purpose, NOTICE)
    verifier = FakeVerifier()
    app = create_app(load_settings().model_copy(update={"alert_link_key": SecretStr(LINK_KEY)}))
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    for limit in (limit_account, limit_consent):
        app.dependency_overrides[limit] = lambda: None
    with TestClient(app) as api:
        yield World(session, api, verifier)
