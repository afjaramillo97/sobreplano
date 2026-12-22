"""The advisor's questions per IP and per account, the reserve and the refunds (SPEC 17a)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_advisor_stream import CALL, World, parse_events
from test_rate_limit import Clock, InMemoryCounters

from sobreplano.domain.accounts import Account, Identity
from sobreplano.domain.errors import (
    AdvisorLimitError,
    AdvisorUnavailableError,
    IdentityUnavailableError,
    InvalidTokenError,
)
from sobreplano.interface.api.auth import get_token_verifier
from sobreplano.interface.api.dependencies import get_account_repository, get_ask_advisor
from sobreplano.interface.api.rate_limit import Bucket, RateLimiter

ANA, LUIS, UNFINISHED = uuid4(), uuid4(), uuid4()
TOKENS = {"ana": ANA, "luis": LUIS, "unfinished": UNFINISHED}
NOW = datetime(2026, 12, 22, tzinfo=UTC)


class Verifier:
    down = False

    def verify(self, token: str) -> Identity:
        if self.down:
            raise IdentityUnavailableError("keys down")
        if token not in TOKENS:
            raise InvalidTokenError("unknown")
        return Identity(TOKENS[token], None, NOW)


class Accounts:
    def get(self, user_id: UUID) -> Account | None:
        return None if user_id == UNFINISHED else Account(user_id, "Ana", NOW, NOW)


class Quota(World):
    """The stream's world with accounts, a clock the test moves and the counters at hand."""

    def __init__(self, *, accounts_enabled: bool = True) -> None:
        super().__init__(accounts_enabled=accounts_enabled)
        self.counters = InMemoryCounters()
        self.clock = Clock()
        self.limiter = RateLimiter(self.counters, self.settings, self.clock)
        self.verifier = Verifier()

    def client(self) -> TestClient:
        client = super().client()
        overrides: dict[Any, Any] = client.app.dependency_overrides  # type: ignore[attr-defined]
        overrides[get_token_verifier] = lambda: self.verifier
        overrides[get_account_repository] = Accounts
        return client

    def question(self, client: TestClient, who: str | None = None, **body: object) -> Any:
        """One question a minute later, so only the day's limit can refuse it."""
        self.clock.now += timedelta(minutes=1)
        headers = {} if who is None else {"Authorization": f"Bearer {who}"}
        return client.post(
            "/advisor/chat/stream", json={"message": "Hola", **body}, headers=headers
        )

    def used(self, bucket: Bucket) -> int:
        return sum(
            hits
            for (group, kind, _, _), hits in self.counters.hits.items()
            if (group, kind) == (bucket, "day")
        )


@pytest.fixture
def quota() -> Quota:
    return Quota()


@pytest.fixture
def client(quota: Quota) -> Iterator[TestClient]:
    with quota.client() as client:
        yield client


def left(response: Any) -> int:
    assert response.status_code == 200
    name, data = parse_events(response.text)[-1]
    assert name == "answer"
    return data["remaining_today"]


def test_without_an_account_the_eleventh_is_429_and_the_tenth_says_zero(
    client: TestClient, quota: Quota
) -> None:
    assert [left(quota.question(client)) for _ in range(10)] == list(range(9, -1, -1))
    refused = quota.question(client)
    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) > 3600  # the day, not the minute


def test_with_an_account_the_thirty_first_is_429(client: TestClient, quota: Quota) -> None:
    assert [left(quota.question(client, "ana")) for _ in range(30)] == list(range(29, -1, -1))
    assert quota.question(client, "ana").status_code == 429


def test_each_account_and_the_ip_count_apart(client: TestClient, quota: Quota) -> None:
    for _ in range(11):
        quota.question(client)
    assert left(quota.question(client, "ana")) == 29  # signing in lets them go on at once
    assert left(quota.question(client, "luis")) == 29


def test_an_unfinished_account_is_anonymous(client: TestClient, quota: Quota) -> None:
    assert left(quota.question(client, "unfinished")) == 9


def test_a_bad_token_is_401_and_spends_nothing(client: TestClient, quota: Quota) -> None:
    response = quota.question(client, "forged")
    assert response.status_code == 401
    assert quota.counters.hits == {}


def test_without_the_signing_keys_only_who_signed_in_notices(
    client: TestClient, quota: Quota
) -> None:
    quota.verifier.down = True
    assert quota.question(client, "ana").status_code == 503
    assert left(quota.question(client)) == 9


def test_with_accounts_off_everyone_has_thirty_and_no_token_is_read() -> None:
    quota = Quota(accounts_enabled=False)
    quota.usage.spent = Decimal("0.19")  # no reserve either
    with quota.client() as client:
        assert left(quota.question(client)) == 29
        assert left(quota.question(client, "forged")) == 28


# The reserve


def test_the_reserve_is_for_the_accounts(client: TestClient, quota: Quota) -> None:
    quota.usage.spent = Decimal("0.12")
    refused = quota.question(client)
    assert (refused.status_code, refused.json()) == (
        503,
        {"detail": "advisor budget without an account exhausted for today"},
    )
    assert left(quota.question(client, "ana")) == 29


def test_the_whole_budget_stops_everyone_with_its_own_detail(
    client: TestClient, quota: Quota
) -> None:
    quota.usage.spent = Decimal("0.20")
    for who in (None, "ana"):
        refused = quota.question(client, who)
        assert refused.status_code == 503
        assert refused.json() == {"detail": "advisor budget exhausted for today"}


# Only an answered question counts


@pytest.mark.parametrize(("who", "full"), [(None, 9), ("ana", 29)])
def test_a_refusal_before_the_stream_is_given_back(
    client: TestClient, quota: Quota, who: str | None, full: int
) -> None:
    ended = quota.threads.create()
    quota.threads.turns[ended] = 20
    assert quota.question(client, who, thread_id=str(uuid4())).status_code == 404
    assert quota.question(client, who, thread_id=str(ended)).status_code == 409
    assert quota.question(client, who, message="").status_code == 422
    quota.usage.spent = Decimal("0.20")
    assert quota.question(client, who).status_code == 503
    quota.usage.spent = Decimal(0)
    assert left(quota.question(client, who)) == full


@pytest.mark.parametrize(
    "error",
    [AdvisorUnavailableError("down"), AdvisorLimitError("rounds", [CALL]), RuntimeError("bug")],
)
def test_a_turn_that_ends_in_error_is_given_back(
    client: TestClient, quota: Quota, error: Exception
) -> None:
    quota.agent.error = error
    assert parse_events(quota.question(client).text)[-1][0] == "error"
    quota.agent.error = None
    assert left(quota.question(client)) == 9


def test_the_json_endpoint_gives_it_back_too(quota: Quota) -> None:
    client = quota.client()
    client.app.dependency_overrides[get_ask_advisor] = lambda: quota.ask  # type: ignore[attr-defined]
    quota.agent.error = AdvisorUnavailableError("down")
    with client:
        assert client.post("/advisor/chat", json={"message": "Hola"}).status_code == 503
    assert quota.used(Bucket.ADVISOR) == 0


def test_the_minute_limit_costs_no_question_and_is_not_given_back(
    client: TestClient, quota: Quota
) -> None:
    codes = [
        client.post("/advisor/chat/stream", json={"message": "Hola"}).status_code for _ in range(7)
    ]
    assert codes == [200] * 5 + [429] * 2
    assert quota.used(Bucket.ADVISOR) == 5


def test_a_failed_refund_does_not_hide_the_error(client: TestClient, quota: Quota) -> None:
    quota.usage.spent = Decimal("0.20")
    counters_hit = quota.counters.hit

    def hit_then_break(*args: Any) -> Any:
        counts = counters_hit(*args)
        quota.counters.down = True
        return counts

    quota.counters.hit = hit_then_break  # type: ignore[method-assign]
    assert quota.question(client).json() == {"detail": "advisor budget exhausted for today"}


# What the counters hold


def test_the_counters_hold_no_id(client: TestClient, quota: Quota) -> None:
    quota.question(client, "ana")
    (key,) = {client_key for _, _, client_key, _ in quota.counters.hits}
    assert key == quota.limiter.account_key(ANA)
    assert ANA.hex not in key and str(ANA) not in key


def test_a_deleted_account_leaves_no_counter(client: TestClient, quota: Quota) -> None:
    quota.question(client, "ana")
    quota.question(client, "luis")
    assert list(quota.limiter.questions_of(ANA).values()) == [1]
    quota.limiter.forget_account(ANA)
    assert quota.limiter.questions_of(ANA) == {}
    assert list(quota.limiter.questions_of(LUIS).values()) == [1]
