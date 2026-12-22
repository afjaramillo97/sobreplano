"""Origin secret and client IP header (SPEC 12): only the Worker gets through, no database."""

from collections.abc import Iterator
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from sobreplano.domain.advisor import AdvisorAnswer, AdvisorReply
from sobreplano.domain.listings import (
    DeveloperSummary,
    ProjectDetail,
    ProjectFilters,
    ProjectPage,
    ProjectSort,
)
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.api.dependencies import (
    get_ask_advisor,
    get_project_listing_query,
    get_session,
)
from sobreplano.interface.api.main import create_app
from sobreplano.interface.api.rate_limit import limit_advisor, limit_detail, limit_list

UNUSED_URL = "postgresql+psycopg://unused@127.0.0.1:1/unused"
SECRET = "s3cr3t-from-the-worker"  # noqa: S105 - test value
GOOD = {"X-Origin-Secret": SECRET, "X-Client-IP": "203.0.113.7"}


class EmptyQuery:
    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage:
        return ProjectPage(items=[], total=0)

    def get_project(self, slug: str) -> ProjectDetail | None:
        return None

    def list_developers(self) -> list[DeveloperSummary]:
        return []


class FakeSession:
    def execute(self, statement: Any) -> None:
        pass

    def commit(self) -> None:
        pass


class Calls:
    """Counts what a refused request must never reach: the limits and the advisor."""

    def __init__(self) -> None:
        self.limits = 0
        self.advisor = 0

    def limit(self) -> None:
        self.limits += 1

    def ask(
        self,
        thread_id: UUID | None,
        message: str,
        today: date,
        context: object = None,
        budget_usd: object = None,
    ) -> AdvisorAnswer:
        self.advisor += 1
        reply = AdvisorReply(text="Hola.", tools_used=[], llm_calls=[], tool_calls=[])
        return AdvisorAnswer(thread_id=uuid4(), reply=reply)


def make_client(calls: Calls, **settings: Any) -> TestClient:
    app = create_app(Settings(database_url=UNUSED_URL, **settings))
    app.dependency_overrides[get_project_listing_query] = EmptyQuery
    app.dependency_overrides[get_session] = FakeSession
    app.dependency_overrides[get_ask_advisor] = lambda: calls.ask
    for limit in (limit_list, limit_detail, limit_advisor):
        app.dependency_overrides[limit] = calls.limit
    return TestClient(app)


PRODUCTION: dict[str, Any] = {
    "origin_secret": SecretStr(SECRET),
    "client_ip_header": "x-client-ip",
    "rate_limit_key": SecretStr("hmac-key"),
}


@pytest.fixture
def calls() -> Calls:
    return Calls()


@pytest.fixture
def client(calls: Calls) -> Iterator[TestClient]:
    with make_client(calls, **PRODUCTION) as client:
        yield client


ROUTES = [
    ("GET", "/health"),
    ("GET", "/projects?limit=1"),
    ("GET", "/projects/alpha"),
    ("GET", "/developers"),
    ("GET", "/robots.txt"),
    ("POST", "/advisor/chat"),
    ("POST", "/advisor/chat/stream"),
]


def call(
    client: TestClient, method: str, path: str, headers: dict[str, str], message: str = "hola"
) -> Any:
    if method == "POST":
        return client.post(path, json={"message": message}, headers=headers)
    return client.get(path, headers=headers)


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_without_the_secret_every_route_is_403(
    client: TestClient, calls: Calls, method: str, path: str
) -> None:
    response = call(client, method, path, {"X-Client-IP": "203.0.113.7"})
    assert response.status_code == 403
    assert response.json() == {"detail": "forbidden"}
    # Refused before any other dependency: nothing counted, nothing asked.
    assert (calls.limits, calls.advisor) == (0, 0)


@pytest.mark.parametrize("secret", ["wrong", SECRET[:-1], SECRET + "x", ""])
def test_a_wrong_secret_is_403(client: TestClient, calls: Calls, secret: str) -> None:
    headers = {"X-Origin-Secret": secret, "X-Client-IP": "203.0.113.7"}
    assert client.get("/projects", headers=headers).status_code == 403
    assert calls.limits == 0


@pytest.mark.parametrize("ip", [None, "", "not-an-ip", "203.0.113.7, 10.0.0.1", "999.1.1.1"])
def test_the_right_secret_without_a_valid_client_ip_is_400(
    client: TestClient, calls: Calls, ip: str | None
) -> None:
    headers = {"X-Origin-Secret": SECRET}
    if ip is not None:
        headers["X-Client-IP"] = ip
    response = client.get("/projects", headers=headers)
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid client ip"}
    assert calls.limits == 0


@pytest.mark.parametrize("ip", ["203.0.113.7", "2001:db8::1"])
def test_the_right_secret_and_an_ip_get_through(client: TestClient, ip: str) -> None:
    response = client.get("/projects", headers={"X-Origin-Secret": SECRET, "X-Client-IP": ip})
    assert response.status_code == 200


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_passes_the_check_through_the_worker(
    client: TestClient, method: str, path: str
) -> None:
    # An empty message is 422 after the origin check, before the advisor opens Postgres.
    response = call(client, method, path, GOOD, message="")
    assert response.status_code in {200, 404, 422}


def test_without_an_origin_secret_nothing_changes(calls: Calls) -> None:
    with make_client(calls) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/projects").status_code == 200
        assert client.post("/advisor/chat", json={"message": "hola"}).status_code == 200


def test_the_secret_alone_needs_no_ip_header(calls: Calls) -> None:
    settings = {key: value for key, value in PRODUCTION.items() if key != "client_ip_header"}
    with make_client(calls, **settings) as client:
        assert client.get("/projects", headers={"X-Origin-Secret": SECRET}).status_code == 200


def test_the_app_refuses_to_start_with_a_secret_and_no_rate_limit_key(calls: Calls) -> None:
    app_client = make_client(calls, origin_secret=SecretStr(SECRET))
    with pytest.raises(RuntimeError, match="RATE_LIMIT_KEY"), app_client:
        pass


def test_the_app_refuses_to_start_with_an_empty_secret(calls: Calls) -> None:
    app_client = make_client(
        calls, origin_secret=SecretStr(""), rate_limit_key=SecretStr("hmac-key")
    )
    with pytest.raises(RuntimeError, match="empty"), app_client:
        pass
