"""Checks Supabase Auth's access tokens against its public keys (SPEC 17a).

Only ES256 passes: accepting HS256 too would let anyone sign a token with the public key as the
secret. The keys are cached, so a request normally calls nobody, and a short outage of Supabase
leaves nobody out: the keys already read serve for a day.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import jwt
from pydantic import BaseModel, ValidationError

from sobreplano.domain.accounts import Identity, SignInMethod
from sobreplano.domain.errors import IdentityUnavailableError, InvalidTokenError

logger = logging.getLogger(__name__)

ALGORITHM = "ES256"
AUDIENCE = "authenticated"
KEYS_MAX_AGE = timedelta(minutes=10)
# An unknown key id asks for the keys again (they may have rotated), at most this often: the id
# is whatever the client wrote.
UNKNOWN_KEY_REFRESH = timedelta(minutes=1)
# While the keys cannot be refreshed, the ones already read are still good, up to this age.
KEYS_MAX_AGE_IN_OUTAGE = timedelta(hours=24)
# After a failed read, no request asks again before this: each would wait for the timeout.
FAILED_FETCH_RETRY = timedelta(seconds=30)
FETCH_TIMEOUT_SECONDS = 3.0
CLOCK_LEEWAY_SECONDS = 10
# The sign-ins the site offers, as Supabase names them in `amr`. Any other is refused, above all
# "password": only someone who registered another person's email has one (docs/accounts.md).
METHODS = {"otp": SignInMethod.EMAIL, "oauth": SignInMethod.GOOGLE}


class _SignIn(BaseModel):
    method: str
    timestamp: int


class _Claims(BaseModel):
    sub: UUID
    session_id: UUID | None = None
    amr: list[_SignIn]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SupabaseTokenVerifier:
    """TokenVerifier for one Supabase project. Thread-safe; one per app."""

    def __init__(
        self,
        supabase_url: str,
        client: httpx.Client | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._issuer = f"{supabase_url.rstrip('/')}/auth/v1"
        self._client = client or httpx.Client(timeout=FETCH_TIMEOUT_SECONDS)
        self._clock = clock
        self._lock = threading.Lock()
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: datetime | None = None
        self._failed_at: datetime | None = None  # the last read, if it failed

    def verify(self, token: str) -> Identity:
        """Who the token belongs to, once its signature, issuer, audience and expiry pass.

        Raises:
            InvalidTokenError: if any of them fails, or the sign-in is not one the site offers.
            IdentityUnavailableError: if Supabase's keys cannot be read and the ones kept do not
                serve: there are none, they are over a day old, or the token names another.
        """
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as error:
            raise InvalidTokenError("not a token") from error
        kid = header.get("kid")
        # Before asking for keys: a token that can never pass costs no request.
        if header.get("alg") != ALGORITHM or not isinstance(kid, str):
            raise InvalidTokenError("not signed with a known kind of key")
        key = self._key(kid)
        try:
            payload: dict[str, Any] = jwt.decode(  # pyright: ignore[reportUnknownMemberType]
                token,
                key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=self._issuer,
                leeway=CLOCK_LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            claims = _Claims.model_validate(payload)
        except (jwt.InvalidTokenError, ValidationError) as error:
            # Neither the token nor its claims go in the message: it may be logged.
            raise InvalidTokenError(type(error).__name__) from None
        latest = max(claims.amr, key=lambda sign_in: sign_in.timestamp, default=None)
        method = METHODS.get(latest.method) if latest is not None else None
        if latest is None or method is None:
            raise InvalidTokenError("not a sign-in the site offers")
        return Identity(
            user_id=claims.sub,
            session_id=claims.session_id,
            signed_in_at=datetime.fromtimestamp(latest.timestamp, UTC),
            method=method,
        )

    def _key(self, kid: str) -> jwt.PyJWK:
        with self._lock:
            now = self._clock()
            if self._must_refresh(kid, now):
                self._refresh(kid, now)
            key = self._keys.get(kid)
        if key is None:
            raise InvalidTokenError("unknown signing key")
        return key

    def _must_refresh(self, kid: str, now: datetime) -> bool:
        if self._fetched_at is None:
            return True
        age = now - self._fetched_at
        return age > KEYS_MAX_AGE or (kid not in self._keys and age >= UNKNOWN_KEY_REFRESH)

    def _refresh(self, kid: str, now: datetime) -> None:
        """Read the keys again; if that fails, accept the kept one while it is recent enough.

        Raises:
            IdentityUnavailableError: if it fails, or has just failed, and no kept key serves.
        """
        error: IdentityUnavailableError | None = None
        if self._failed_at is None or now - self._failed_at >= FAILED_FETCH_RETRY:
            try:
                self._fetch(now)
                return
            except IdentityUnavailableError as failed:
                self._failed_at = now
                error = failed
                logger.warning("the signing keys could not be read")
        kept = self._fetched_at is not None and now - self._fetched_at <= KEYS_MAX_AGE_IN_OUTAGE
        if kept and kid in self._keys:
            return
        raise error or IdentityUnavailableError("signing keys: the last read has just failed")

    def _fetch(self, now: datetime) -> None:
        try:
            response = self._client.get(f"{self._issuer}/.well-known/jwks.json")
            response.raise_for_status()
            entries: list[dict[str, Any]] = response.json()["keys"]
            keys = {
                entry["kid"]: jwt.PyJWK.from_dict(entry)
                for entry in entries
                if entry.get("alg") == ALGORITHM
            }
        except (httpx.HTTPError, ValueError, KeyError, TypeError, jwt.PyJWTError) as error:
            raise IdentityUnavailableError(f"signing keys: {type(error).__name__}") from error
        self._keys = keys
        self._fetched_at = now
        self._failed_at = None
