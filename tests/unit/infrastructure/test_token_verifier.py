"""The token verifier with real ES256 keys and a fake JWKS endpoint: no network."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from sobreplano.domain.accounts import SignInMethod
from sobreplano.domain.errors import IdentityUnavailableError, InvalidTokenError
from sobreplano.infrastructure.auth.token_verifier import SupabaseTokenVerifier

URL = "https://project.supabase.co"
ISSUER = f"{URL}/auth/v1"
USER, SESSION = uuid4(), uuid4()


class Key:
    def __init__(self, kid: str) -> None:
        self.kid = kid
        self.private = ec.generate_private_key(ec.SECP256R1())

    def jwk(self) -> dict[str, Any]:
        public: dict[str, Any] = json.loads(ECAlgorithm.to_jwk(self.private.public_key()))
        return {**public, "kid": self.kid, "alg": "ES256", "use": "sig"}


class World:
    """Supabase's keys, a clock, and how many times the keys were asked for."""

    def __init__(self) -> None:
        self.key = Key("one")
        self.published = [self.key]
        self.down = False
        self.fetches = 0
        self.now = datetime.now(UTC)
        client = httpx.Client(transport=httpx.MockTransport(self._answer))
        self.verifier = SupabaseTokenVerifier(f"{URL}/", client, lambda: self.now)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"{ISSUER}/.well-known/jwks.json"
        self.fetches += 1
        if self.down:
            return httpx.Response(503)
        return httpx.Response(200, json={"keys": [key.jwk() for key in self.published]})

    def claims(self, **changes: Any) -> dict[str, Any]:
        now = int(datetime.now(UTC).timestamp())
        claims = {
            "iss": ISSUER,
            "aud": "authenticated",
            "sub": str(USER),
            "exp": now + 3600,
            "iat": now,
            "session_id": str(SESSION),
            "amr": [{"method": "otp", "timestamp": now - 60}],
        } | changes
        return {name: value for name, value in claims.items() if value is not None}

    def token(self, key: Key | None = None, **changes: Any) -> str:
        key = key or self.key
        return jwt.encode(self.claims(**changes), key.private, "ES256", {"kid": key.kid})


@pytest.fixture
def world() -> World:
    return World()


def test_a_good_token_says_who_and_when(world: World) -> None:
    identity = world.verifier.verify(world.token())
    assert (identity.user_id, identity.session_id) == (USER, SESSION)
    assert identity.method is SignInMethod.EMAIL
    assert identity.signed_in_recently(datetime.now(UTC))


def test_the_latest_sign_in_counts(world: World) -> None:
    amr = [{"method": "oauth", "timestamp": 2_000}, {"method": "otp", "timestamp": 1_000}]
    identity = world.verifier.verify(world.token(amr=amr))
    assert identity.method is SignInMethod.GOOGLE
    assert identity.signed_in_at == datetime.fromtimestamp(2_000, UTC)


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": 1_000_000_000},
        {"exp": None},
        {"iss": "https://other.supabase.co/auth/v1"},
        {"iss": None},
        {"aud": "anon"},
        {"aud": None},
        {"sub": "not-a-uuid"},
        {"sub": None},
        {"amr": None},
        {"amr": []},
        {"amr": [{"method": "password", "timestamp": 1}]},
    ],
)
def test_a_token_with_a_bad_claim_is_refused(world: World, changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(world.token(**changes))


def test_a_signature_of_another_key_is_refused(world: World) -> None:
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(world.token(Key("one")))  # same id, other key


def test_hs256_signed_with_the_public_key_is_refused(world: World) -> None:
    public = world.key.private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )

    def part(data: bytes) -> bytes:
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    # By hand: PyJWT refuses to sign with a public key.
    head = part(json.dumps({"alg": "HS256", "kid": "one", "typ": "JWT"}).encode())
    signed = head + b"." + part(json.dumps(world.claims()).encode())
    forged = signed + b"." + part(hmac.new(public, signed, hashlib.sha256).digest())
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(forged.decode())
    assert world.fetches == 0


def test_an_unsigned_token_is_refused(world: World) -> None:
    unsigned = jwt.encode(world.claims(), "", "none", {"kid": "one"})
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(unsigned)


@pytest.mark.parametrize("token", ["", "x", "a.b.c", "é.é.é"])
def test_something_else_is_refused(world: World, token: str) -> None:
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(token)


def test_the_keys_are_kept_ten_minutes(world: World) -> None:
    for minutes, fetches in ((0, 1), (10, 1), (1, 2)):
        world.now += timedelta(minutes=minutes)
        world.verifier.verify(world.token())
        assert world.fetches == fetches


def test_a_new_key_is_fetched_at_most_once_a_minute(world: World) -> None:
    world.verifier.verify(world.token())
    new = Key("two")
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(world.token(new))
    assert world.fetches == 1  # the keys are seconds old
    world.published.append(new)
    world.now += timedelta(minutes=1)
    assert world.verifier.verify(world.token(new)).user_id == USER
    assert world.fetches == 2


def test_without_the_keys_nothing_can_be_said(world: World) -> None:
    world.down = True
    with pytest.raises(IdentityUnavailableError):
        world.verifier.verify(world.token())


def test_in_an_outage_the_keys_kept_serve_for_a_day(world: World) -> None:
    world.verifier.verify(world.token())
    world.down = True
    world.now += timedelta(hours=24)
    assert world.verifier.verify(world.token()).user_id == USER
    world.now += timedelta(seconds=1)
    with pytest.raises(IdentityUnavailableError):
        world.verifier.verify(world.token())


def test_in_an_outage_an_unknown_key_cannot_be_checked(world: World) -> None:
    world.verifier.verify(world.token())
    world.down = True
    world.now += timedelta(hours=1)
    with pytest.raises(IdentityUnavailableError):
        world.verifier.verify(world.token(Key("two")))
    # Whoever has a known one still gets in, whatever others send.
    assert world.verifier.verify(world.token()).user_id == USER


def test_in_an_outage_a_forged_signature_is_still_refused(world: World) -> None:
    world.verifier.verify(world.token())
    world.down = True
    world.now += timedelta(hours=1)
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(world.token(Key(world.key.kid)))


@pytest.mark.parametrize("had_keys", [True, False])
def test_an_outage_is_not_asked_about_in_every_request(world: World, had_keys: bool) -> None:
    if had_keys:
        world.verifier.verify(world.token())
        world.now += timedelta(hours=1)
    before = world.fetches
    world.down = True

    def ask() -> None:
        if had_keys:
            world.verifier.verify(world.token())
        else:
            with pytest.raises(IdentityUnavailableError):
                world.verifier.verify(world.token())

    for _ in range(5):
        ask()
    assert world.fetches == before + 1
    world.now += timedelta(seconds=30)
    ask()
    assert world.fetches == before + 2


def test_when_the_outage_ends_the_keys_are_read_again(world: World) -> None:
    world.verifier.verify(world.token())
    world.down = True
    world.now += timedelta(hours=1)
    world.verifier.verify(world.token())
    new = Key("two")
    world.published, world.down = [new], False
    world.now += timedelta(seconds=30)
    assert world.verifier.verify(world.token(new)).user_id == USER
    # The key Supabase withdrew no longer serves.
    with pytest.raises(InvalidTokenError):
        world.verifier.verify(world.token())


def test_the_error_does_not_carry_the_token(world: World) -> None:
    token = world.token(aud="anon")
    with pytest.raises(InvalidTokenError) as caught:
        world.verifier.verify(token)
    assert token not in str(caught.value) and str(USER) not in str(caught.value)
