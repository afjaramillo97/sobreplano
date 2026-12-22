"""Rate limits per client and group of routes: 429 with Retry-After, counted in Postgres.

The client is its IP, or its account for the advisor's questions of who signed in (SPEC 17a).
"""

import hashlib
import hmac
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from sobreplano.domain.errors import RateLimitStoreError
from sobreplano.domain.ports import RateLimitRepository
from sobreplano.domain.rate_limit import (
    BOGOTA,
    Limit,
    Remaining,
    check_limit,
    remaining,
    windows_at,
)
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.api.auth import AdvisorCallerDep
from sobreplano.interface.api.origin import verified_client_ip

logger = logging.getLogger(__name__)

# Development only: production sets RATE_LIMIT_KEY (SPEC 12). A fixed key keeps the hashes
# stable between restarts, but anyone who reads this file can reverse them.
DEVELOPMENT_KEY = b"sobreplano-development-rate-limit-key"
CLIENT_KEY_LENGTH = 32
UNKNOWN_CLIENT = "unknown"


class Bucket(StrEnum):
    """Groups of routes that share a limit."""

    LIST = "list"
    DETAIL = "detail"
    ADVISOR = "advisor"
    ADVISOR_ACCOUNT = "advisor_account"  # keyed by the account, not the IP
    CONSENT = "consent"
    EVENTS = "events"
    ACCOUNT = "account"


# Each advisor message costs money, a consent event can never be deleted, and the limit is all
# that keeps the event totals honest: these are refused when the counters are down.
FAIL_CLOSED = frozenset({Bucket.ADVISOR, Bucket.ADVISOR_ACCOUNT, Bucket.CONSENT, Bucket.EVENTS})


def limits_from(settings: Settings) -> dict[Bucket, Limit]:
    """The limit of each group of routes, from the settings."""
    return {
        Bucket.LIST: Limit(settings.rate_limit_list_per_minute, settings.rate_limit_list_per_day),
        Bucket.DETAIL: Limit(
            settings.rate_limit_detail_per_minute, settings.rate_limit_detail_per_day
        ),
        Bucket.ADVISOR: Limit(
            settings.rate_limit_advisor_per_minute,
            settings.rate_limit_advisor_anonymous_per_day
            if settings.accounts_enabled
            else settings.rate_limit_advisor_per_day,
        ),
        Bucket.ADVISOR_ACCOUNT: Limit(
            settings.rate_limit_advisor_account_per_minute,
            settings.rate_limit_advisor_account_per_day,
        ),
        Bucket.CONSENT: Limit(
            settings.rate_limit_consent_per_minute, settings.rate_limit_consent_per_day
        ),
        Bucket.EVENTS: Limit(
            settings.rate_limit_events_per_minute, settings.rate_limit_events_per_day
        ),
        Bucket.ACCOUNT: Limit(
            settings.rate_limit_account_per_minute, settings.rate_limit_account_per_day
        ),
    }


def client_ip(client_host: str | None, forwarded_for: str | None, trusted_hops: int) -> str:
    """The IP to limit: the socket peer, or with trusted proxies the X-Forwarded-For entry
    that many hops from the right.

    Each trusted proxy appends the address it received the request from, so the entry at
    trusted_hops from the right is the client as the outermost trusted proxy saw it; entries
    to its left can be forged by the client. With fewer entries than hops the header is not
    what the proxies would write, so the socket peer is used.
    """
    if trusted_hops > 0 and forwarded_for:
        entries = [entry.strip() for entry in forwarded_for.split(",") if entry.strip()]
        if len(entries) >= trusted_hops:
            return entries[-trusted_hops]
    return client_host or UNKNOWN_CLIENT


class AdvisorPass:
    """One counted question: what is left of the day, and how to give the question back.

    Only an answered question counts: a failure of ours, or a conversation that cannot go on,
    returns it. The minute is not returned, or failing on purpose would skip that limit.
    """

    def __init__(self, remaining_today: int, give_back: Callable[[], None]) -> None:
        self.remaining_today = remaining_today
        self._give_back = give_back
        self._returned = False

    def refund(self) -> None:
        """Return the question to the client's day, once however many times it is called."""
        if not self._returned:
            self._returned = True
            self._give_back()


class RateLimiter:
    """Counts each request and raises 429 when its client goes over its group's limit."""

    def __init__(
        self,
        repository: RateLimitRepository,
        settings: Settings,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._enabled = settings.rate_limits_enabled
        self._trusted_hops = settings.trusted_proxy_hops
        self._clock = clock
        self._limits = limits_from(settings)
        if settings.rate_limit_key is None or not settings.rate_limit_key.get_secret_value():
            if self._enabled:
                logger.warning("RATE_LIMIT_KEY is not set: client hashes use the development key")
            self._key = DEVELOPMENT_KEY
        else:
            self._key = settings.rate_limit_key.get_secret_value().encode()

    def client_key(self, ip: str) -> str:
        """HMAC-SHA256 of the IP with the secret key, hex, cut to 32 characters.

        A plain hash of an IPv4 is reversed by trying all 2^32 of them; the key prevents it.
        """
        digest = hmac.new(self._key, ip.encode(), hashlib.sha256).hexdigest()
        return digest[:CLIENT_KEY_LENGTH]

    def account_key(self, user_id: UUID) -> str:
        """HMAC of an account's id: the counters hold no id either."""
        return self.client_key(f"account:{user_id}")

    def check(self, bucket: Bucket, request: Request) -> Remaining | None:
        """Count this request for its client's IP and let it through, or refuse it. As count."""
        if not self._enabled:
            return None
        return self.count(bucket, self._ip_key(request))

    def check_advisor(self, request: Request, account: UUID | None) -> AdvisorPass | None:
        """Count one question to the advisor, for the account or, without one, for the IP.

        Returns None when the limits are off. A question refused by the minute is given back:
        it was not answered.

        Raises:
            HTTPException: 429 or 503, as count.
        """
        if not self._enabled:
            return None
        bucket = Bucket.ADVISOR if account is None else Bucket.ADVISOR_ACCOUNT
        key = self._ip_key(request) if account is None else self.account_key(account)
        day_start = windows_at(self._clock()).day_start

        def give_back() -> None:
            try:
                self._repository.refund_day(bucket, key, day_start)
            except RateLimitStoreError as error:
                # The person loses one question; the answer they are owed is the original error.
                logger.error("rate limit refund failed bucket=%s: %s", bucket, error)

        try:
            left = self.count(bucket, key)
        except HTTPException as error:
            if error.status_code == 429:
                give_back()
            raise
        return None if left is None else AdvisorPass(left.day, give_back)

    def questions_of(self, account: UUID) -> dict[date, int]:
        """The questions still counted for an account, by day in Bogotá, for its download.

        Raises:
            RateLimitStoreError: if the counters are down.
        """
        days = self._repository.days_of(Bucket.ADVISOR_ACCOUNT, self.account_key(account))
        return {start.astimezone(BOGOTA).date(): hits for start, hits in days.items()}

    def forget_account(self, account: UUID) -> None:
        """Delete the counters of a deleted account; if it fails they go in two days anyway."""
        try:
            self._repository.forget(Bucket.ADVISOR_ACCOUNT, self.account_key(account))
        except RateLimitStoreError as error:
            logger.error("rate limit forget failed: %s", error)

    def _ip_key(self, request: Request) -> str:
        # Behind the Worker its header wins; X-Forwarded-For could be forged by the client.
        ip = verified_client_ip(request) or client_ip(
            request.client.host if request.client else None,
            request.headers.get("x-forwarded-for"),
            self._trusted_hops,
        )
        return self.client_key(ip)

    def count(self, bucket: Bucket, key: str) -> Remaining | None:
        """Count one request of a client key and let it through, or refuse it.

        Returns what the client may still ask in each window after this request, or None
        when the counters are down for a group that is still served.

        Raises:
            HTTPException: 429 with Retry-After when a window's limit is exceeded; 503 when
                the counters are down and the group fails closed (the advisor).
        """
        now = self._clock()
        windows = windows_at(now)
        try:
            counts = self._repository.hit(bucket, key, windows.minute_start, windows.day_start)
        except RateLimitStoreError as error:
            if bucket in FAIL_CLOSED:
                logger.error("rate limit store down, refusing bucket=%s: %s", bucket, error)
                raise HTTPException(503, detail="service unavailable") from error
            logger.error("rate limit store down, serving bucket=%s: %s", bucket, error)
            return None
        limit = self._limits[bucket]
        exceeded = check_limit(counts, limit, windows, now)
        if exceeded is None:
            return remaining(counts, limit)
        logger.warning(
            "rate_limited bucket=%s window=%s client=%s", bucket, exceeded.window, key[:8]
        )
        raise HTTPException(
            429,
            detail="too many requests",
            headers={"Retry-After": str(exceeded.retry_after_seconds)},
        )


def get_rate_limiter(request: Request) -> RateLimiter:
    """The app's limiter, built once in the lifespan."""
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]


def limit_list(request: Request, limiter: RateLimiterDep) -> None:
    """Rate limit of GET /projects and GET /developers."""
    limiter.check(Bucket.LIST, request)


def limit_detail(request: Request, limiter: RateLimiterDep) -> None:
    """Rate limit of GET /projects/{slug}, the narrowest: it returns the price history."""
    limiter.check(Bucket.DETAIL, request)


def limit_advisor(
    request: Request, limiter: RateLimiterDep, caller: AdvisorCallerDep
) -> Iterator[AdvisorPass | None]:
    """Rate limit of POST /advisor/chat and /advisor/chat/stream; the pass, if counted.

    Whatever refuses the request after this (422, 404, 409, 503) gives the question back. A
    stream that ends in an `error` event does it itself: by then this has nothing to catch.
    """
    advisor_pass = limiter.check_advisor(request, caller.account)
    try:
        yield advisor_pass
    except Exception:
        if advisor_pass is not None:
            advisor_pass.refund()
        raise


def limit_consent(request: Request, limiter: RateLimiterDep) -> None:
    """Rate limit of POST /consents."""
    limiter.check(Bucket.CONSENT, request)


def limit_events(request: Request, limiter: RateLimiterDep) -> None:
    """Rate limit of POST /events, the only thing that caps it."""
    limiter.check(Bucket.EVENTS, request)


def limit_account(request: Request, limiter: RateLimiterDep) -> None:
    """Rate limit of the /me routes, per IP and counted before the token is checked."""
    limiter.check(Bucket.ACCOUNT, request)


ListRateLimitDep = Annotated[None, Depends(limit_list)]
DetailRateLimitDep = Annotated[None, Depends(limit_detail)]
AdvisorRateLimitDep = Annotated[AdvisorPass | None, Depends(limit_advisor)]
ConsentRateLimitDep = Annotated[None, Depends(limit_consent)]
EventRateLimitDep = Annotated[None, Depends(limit_events)]
AccountRateLimitDep = Annotated[None, Depends(limit_account)]
