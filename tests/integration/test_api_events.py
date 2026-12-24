"""Integration: POST /events adds one to the project's total of the day, and stores nothing else."""

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from sobreplano.domain.accounts import PromptReason
from sobreplano.domain.catalog import Project
from sobreplano.infrastructure.settings import load_settings
from sobreplano.interface.advisor_composition import today_in_bogota
from sobreplano.interface.api.dependencies import get_session
from sobreplano.interface.api.main import create_app
from sobreplano.interface.api.rate_limit import limit_events

pytestmark = pytest.mark.integration

TABLE = "project_events_daily"


@pytest.fixture
def project_slug(project: Project) -> str:
    return project.slug


@pytest.fixture
def api(session: Session) -> Iterator[TestClient]:
    """Every request on the test's rolled-back session, without the limit."""
    app = create_app(load_settings())
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[limit_events] = lambda: None
    with TestClient(app) as client:
        yield client


def totals(session: Session) -> list[tuple[str, str, int]]:
    rows = session.execute(
        text(
            "SELECT p.slug, e.kind, e.count FROM project_events_daily e "
            "JOIN projects p ON p.id = e.project_id WHERE e.day = :day ORDER BY p.slug, e.kind"
        ),
        {"day": today_in_bogota().date()},
    )
    return [(slug, kind, count) for slug, kind, count in rows]


def test_each_event_adds_one_to_its_project_and_kind(
    api: TestClient, session: Session, project_slug: str
) -> None:
    for kind in ("view", "whatsapp", "view"):
        response = api.post("/events", json={"project": project_slug, "kind": kind})
        assert (response.status_code, response.content) == (204, b"")
    assert totals(session) == [(project_slug, "view", 2), (project_slug, "whatsapp", 1)]


def test_an_invitation_adds_one_to_the_site_and_reason(api: TestClient, session: Session) -> None:
    for _ in range(2):
        body = {"site": "auth_prompt", "detail": "advisor_quota"}
        assert api.post("/events", json=body).status_code == 204
    rows = session.execute(
        text("SELECT kind, detail, count FROM site_events_daily WHERE day = :day"),
        {"day": today_in_bogota().date()},
    )
    assert [tuple(row) for row in rows] == [("auth_prompt", "advisor_quota", 2)]
    assert totals(session) == []


@pytest.mark.parametrize("reason", PromptReason)
def test_every_reason_of_an_invitation_is_counted(
    api: TestClient, session: Session, reason: PromptReason
) -> None:
    # The table has its own closed list: a reason missing there would be an error.
    response = api.post("/events", json={"site": "auth_prompt", "detail": reason})
    assert response.status_code == 204
    query = text("SELECT count FROM site_events_daily WHERE kind = 'auth_prompt' AND detail = :r")
    assert session.scalars(query, {"r": reason}).all() == [1]


def test_an_unknown_project_creates_no_row(api: TestClient, session: Session) -> None:
    response = api.post("/events", json={"project": "no-existe", "kind": "view"})
    assert response.status_code == 404
    assert totals(session) == []


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "view"},
        {"project": "torre", "kind": "purchase"},
        {"project": "../torre", "kind": "view"},
        {"project": "Torre", "kind": "view"},
        {"project": "torre", "kind": "view", "visitor": "someone"},
        {"site": "auth_prompt"},
        {"site": "auth_prompt", "detail": "anything"},
        {"site": "auth_prompt", "detail": "header", "visitor": "someone"},
        {"site": "auth_prompt", "detail": "header", "project": "torre", "kind": "view"},
        # Counted by POST /me alone: a browser cannot make accounts up.
        {"site": "account_created", "detail": "header"},
        {"site": "sign_in_method", "detail": "google"},
    ],
)
def test_a_malformed_event_is_refused(
    api: TestClient, session: Session, body: dict[str, str]
) -> None:
    assert api.post("/events", json=body).status_code == 422
    assert totals(session) == []


def test_a_body_over_256_bytes_is_refused(api: TestClient, project_slug: str) -> None:
    body = f'{{"project": "{project_slug}", "kind": "view"}}' + " " * 256
    response = api.post("/events", content=body, headers={"content-type": "application/json"})
    assert response.status_code == 413


def test_the_table_has_no_column_about_the_visitor(session: Session) -> None:
    columns = {column["name"] for column in inspect(session.connection()).get_columns(TABLE)}
    assert columns == {"project_id", "day", "kind", "count"}


def test_nothing_about_the_visitor_is_logged(
    api: TestClient, project_slug: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="sobreplano"):
        api.post(
            "/events",
            json={"project": project_slug, "kind": "site"},
            headers={"user-agent": "Mozilla/5.0 Test"},
        )
    assert [record for record in caplog.records if record.name.startswith("sobreplano")] == []
