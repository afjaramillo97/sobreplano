"""Integration: following, saved searches, the emails' permission and the unsubscribe link."""

import logging
from datetime import date
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from factories import add_price, add_project, add_run, add_unit_type
from fastapi import FastAPI
from people import LINK_KEY, NOTICE, Person, World
from pydantic import SecretStr
from sqlalchemy import text

from sobreplano.domain.alert_links import unsubscribe_token
from sobreplano.domain.alerts import PauseReason
from sobreplano.domain.catalog import Developer, Municipality, Project
from sobreplano.domain.changes import Change, ChangeKind, HoldReason
from sobreplano.infrastructure.db.catalog_change_repository import SqlCatalogChangeRepository
from sobreplano.infrastructure.db.catalog_repository import SqlCatalogRepository
from sobreplano.infrastructure.db.follow_repository import SqlAlertPreferencesRepository
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.settings import Settings

pytestmark = pytest.mark.integration

ROUTES = [
    ("GET", "/me/follows"),
    ("PUT", "/me/follows/velvet"),
    ("DELETE", "/me/follows/velvet"),
    ("GET", "/me/searches"),
    ("POST", "/me/searches"),
    ("DELETE", f"/me/searches/{uuid4()}"),
    ("GET", "/me/alerts"),
    ("PUT", "/me/alerts"),
]
CHOICES = {
    "projects": True,
    "searches": True,
    "subsidy": False,
    "wage": False,
    "frequency": "daily",
}


def answer(*, granted: bool = True, **changes: Any) -> dict[str, Any]:
    return {
        "granted": granted,
        "purpose_version": 1,
        "notice_version": 1,
        "notice_hash": NOTICE,
        "policy_version": 4,
        "locale": "es",
        **changes,
    }


def valid_body(method: str, path: str) -> dict[str, Any] | None:
    if (method, path) == ("POST", "/me/searches"):
        return {"name": "VIS", "filters": {"vis": True}}
    return CHOICES if (method, path) == ("PUT", "/me/alerts") else None


@pytest.fixture
def ana(world: World) -> Person:
    person = world.sign_in()
    world.open(person)
    return person


def follow(world: World, person: Person, slug: str) -> int:
    return world.api.put(f"/me/follows/{slug}", headers=person.headers).status_code


def follows(world: World, person: Person) -> list[dict[str, Any]]:
    return world.api.get("/me/follows", headers=person.headers).json()["follows"]


def set_alerts(world: World, person: Person, **changes: Any) -> Any:
    return world.api.put("/me/alerts", json={**CHOICES, **changes}, headers=person.headers)


def alert_events(world: World, person: Person) -> list[tuple[bool, bool, str]]:
    rows = world.session.execute(
        text(
            "SELECT granted, age_confirmed, channel FROM consent_events"
            " WHERE subject_ref = :id AND purpose_code = 'alerts' AND subject_kind = 'user'"
            " ORDER BY created_at"
        ),
        {"id": person.id},
    )
    return [(row[0], row[1], row[2]) for row in rows]


# Who may enter


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_needs_an_account(world: World, method: str, path: str) -> None:
    body = valid_body(method, path)
    assert world.api.request(method, path, json=body).status_code == 401
    unfinished = world.sign_in()
    response = world.api.request(method, path, json=body, headers=unfinished.headers)
    assert (response.status_code, response.json()["detail"]) == (404, "account not finished")


# Projects


def test_following_a_project(world: World, ana: Person, project: Project) -> None:
    assert follow(world, ana, project.slug) == 204
    assert follow(world, ana, project.slug) == 204
    [followed] = follows(world, ana)
    assert (followed["slug"], followed["last_change"]) == (project.slug, None)
    assert follow(world, ana, "no-existe") == 404

    luis = world.sign_in()
    world.open(luis)
    assert follows(world, luis) == []
    world.api.delete(f"/me/follows/{project.slug}", headers=luis.headers)
    assert len(follows(world, ana)) == 1

    path = f"/me/follows/{project.slug}"
    assert world.api.delete(path, headers=ana.headers).status_code == 204
    assert world.api.delete(path, headers=ana.headers).status_code == 204
    assert follows(world, ana) == []


def test_too_many_projects_is_409(
    world: World, ana: Person, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sobreplano.infrastructure.db.follow_repository.MAX_FOLLOWED_PROJECTS", 0)
    assert follow(world, ana, project.slug) == 409


def test_the_last_change_is_never_one_held_back(
    world: World, ana: Person, project: Project, developer: Developer
) -> None:
    follow(world, ana, project.slug)

    def change(day: int, kind: ChangeKind, held: HoldReason | None = None) -> Change:
        return Change(
            project_id=project.id,
            slug=project.slug,
            project=project.name,
            developer_slug=developer.slug,
            day=date(2026, 12, day),
            kind=kind,
            held=held,
        )

    SqlCatalogChangeRepository(world.session).add(
        [
            change(20, ChangeKind.ON_SALE),
            change(22, ChangeKind.WITHDRAWN, HoldReason.MANY_LEAVING),
        ]
    )
    last = follows(world, ana)[0]["last_change"]
    assert (last["day"], last["kind"], last["unit"]) == ("2026-12-20", "on_sale", None)


# Searches


def test_a_search_is_saved_with_what_it_already_finds(
    world: World, ana: Person, catalog: SqlCatalogRepository, developer: Developer
) -> None:
    prices = SqlPriceObservationRepository(world.session)
    add_run(world.session, developer, 5)
    cheap = add_project(catalog, developer, "Barato", Municipality.CALDAS)
    dear = add_project(catalog, developer, "Caro", Municipality.CALDAS)
    add_price(prices, add_unit_type(catalog, cheap, "A"), 5, 240_000_000)
    add_price(prices, add_unit_type(catalog, dear, "A"), 5, 900_000_000)

    filters = {"developer": developer.slug, "municipalities": ["caldas"], "price_max": 250_000_000}
    body = {"name": "  Caldas, hasta $ 250 M ", "filters": filters}
    response = world.api.post("/me/searches", json=body, headers=ana.headers)
    assert response.status_code == 201
    saved = response.json()
    assert (saved["name"], saved["matching"]) == ("Caldas, hasta $ 250 M", 1)
    assert saved["filters"] == {
        "q": "",
        "price_min": None,
        "bedrooms_min": None,
        "bathrooms_min": None,
        "area_min": None,
        "area_max": None,
        "launch": False,
        "vis": False,
        **filters,
    }
    known = world.session.execute(
        text("SELECT project_id, known FROM saved_search_matches WHERE search_id = :id"),
        {"id": UUID(saved["id"])},
    ).all()
    assert [tuple(row) for row in known] == [(cheap.id, True)]
    assert world.api.get("/me/searches", headers=ana.headers).json() == {"searches": [saved]}

    luis = world.sign_in()
    world.open(luis)
    path = f"/me/searches/{saved['id']}"
    assert world.api.delete(path, headers=luis.headers).status_code == 404
    assert world.api.delete(path, headers=ana.headers).status_code == 204
    assert world.api.get("/me/searches", headers=ana.headers).json() == {"searches": []}


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Todo", "filters": {}},
        {"name": "", "filters": {"vis": True}},
        {"name": "x" * 61, "filters": {"vis": True}},
        {"name": "Al revés", "filters": {"price_min": 2, "price_max": 1}},
        {"name": "Otro", "filters": {"municipalities": ["bogota"]}},
        {"name": "Con orden", "filters": {"vis": True, "sort": "precio"}},
        {"name": "Con mapa", "filters": {"vis": True}, "map": {}},
    ],
)
def test_a_bad_search_is_422(world: World, ana: Person, body: dict[str, Any]) -> None:
    assert world.api.post("/me/searches", json=body, headers=ana.headers).status_code == 422


def test_the_eleventh_search_is_409(world: World, ana: Person) -> None:
    body = {"name": "VIS", "filters": {"vis": True}}
    codes = [
        world.api.post("/me/searches", json=body, headers=ana.headers).status_code
        for _ in range(11)
    ]
    assert codes == [201] * 10 + [409]


# The emails


def test_following_never_turns_the_emails_on(world: World, ana: Person, project: Project) -> None:
    follow(world, ana, project.slug)
    alerts = world.api.get("/me/alerts", headers=ana.headers).json()
    unasked = {"frequency": "weekly", "permission": "none", "paused_reason": None}
    assert alerts == {**CHOICES, **unasked}
    assert alert_events(world, ana) == []


def test_a_no_is_a_full_answer(world: World, ana: Person) -> None:
    saved = set_alerts(world, ana, answer=answer(granted=False)).json()
    assert saved["permission"] == "refused"
    assert alert_events(world, ana) == [(False, True, "web")]


def test_the_permission_copies_the_age_and_is_written_once(world: World, ana: Person) -> None:
    set_alerts(world, ana, answer=answer(), wage=True, frequency="weekly")
    saved = set_alerts(world, ana, answer=answer(), wage=True, frequency="weekly").json()
    assert (saved["permission"], saved["wage"], saved["frequency"]) == ("granted", True, "weekly")
    assert alert_events(world, ana) == [(True, True, "web")]
    # Changing a choice says nothing about the permission.
    assert set_alerts(world, ana).json()["permission"] == "granted"
    assert alert_events(world, ana) == [(True, True, "web")]


@pytest.mark.parametrize("changes", [{"notice_hash": "0" * 64}, {"purpose_version": 2}])
def test_an_answer_to_another_notice_changes_nothing(
    world: World, ana: Person, changes: dict[str, Any]
) -> None:
    assert set_alerts(world, ana, wage=True, answer=answer(**changes)).status_code == 422
    assert not world.api.get("/me/alerts", headers=ana.headers).json()["wage"]
    assert alert_events(world, ana) == []


def test_a_pause_stays_until_the_person_resumes(world: World, ana: Person) -> None:
    preferences = SqlAlertPreferencesRepository(world.session)
    assert preferences.pause(ana.email, PauseReason.BOUNCE)
    assert set_alerts(world, ana, wage=True).json()["paused_reason"] == "bounce"
    assert set_alerts(world, ana, resume=True).json()["paused_reason"] is None
    saved = preferences.get(ana.id)
    assert saved is not None and saved.resumed_at is not None


# The link of an email


def test_the_link_stops_the_emails_without_signing_in(
    world: World, ana: Person, project: Project
) -> None:
    follow(world, ana, project.slug)
    set_alerts(world, ana, answer=answer())
    token = unsubscribe_token(LINK_KEY.encode(), ana.id)
    # As Gmail posts it (RFC 8058).
    for _ in range(2):
        response = world.api.post(
            "/alerts/unsubscribe",
            params={"token": token},
            data={"List-Unsubscribe": "One-Click"},
        )
        assert (response.status_code, response.json()) == (200, {"unsubscribed": True})
    assert alert_events(world, ana) == [(True, True, "web"), (False, True, "email")]
    assert world.api.get("/me/alerts", headers=ana.headers).json()["permission"] == "refused"
    assert len(follows(world, ana)) == 1  # what is followed stays


def test_opening_the_link_does_nothing(world: World, ana: Person) -> None:
    set_alerts(world, ana, answer=answer())
    token = unsubscribe_token(LINK_KEY.encode(), ana.id)
    assert world.api.get("/alerts/unsubscribe", params={"token": token}).status_code == 405
    assert alert_events(world, ana) == [(True, True, "web")]


def test_a_forged_link_is_422_and_a_deleted_account_is_not_told_apart(world: World) -> None:
    def post(token: str) -> int:
        return world.api.post("/alerts/unsubscribe", params={"token": token}).status_code

    assert post(unsubscribe_token(b"another key", uuid4())) == 422
    assert post("x") == 422
    assert post(unsubscribe_token(LINK_KEY.encode(), uuid4())) == 200


def test_without_the_key_the_link_is_503(world: World) -> None:
    app = cast(FastAPI, world.api.app)
    settings = cast(Settings, app.state.settings)
    app.state.settings = settings.model_copy(update={"alert_link_key": SecretStr("")})
    token = unsubscribe_token(b"", uuid4())
    response = world.api.post("/alerts/unsubscribe", params={"token": token})
    assert response.status_code == 503


# Downloading, deleting, logs


def test_the_download_has_it_and_deleting_withdraws_the_permission(
    world: World, ana: Person, project: Project
) -> None:
    follow(world, ana, project.slug)
    set_alerts(world, ana, answer=answer())
    world.api.post(
        "/me/searches", json={"name": "VIS", "filters": {"vis": True}}, headers=ana.headers
    )
    saved = world.api.get("/me/export", headers=ana.headers).json()["saved"]
    assert saved["followed_projects"][0]["slug"] == project.slug
    assert saved["saved_searches"][0]["criteria"]["vis"] is True
    assert saved["alert_preferences"][0]["frequency"] == "daily"
    assert world.api.delete("/me", headers=ana.headers).status_code == 200
    assert alert_events(world, ana) == [(True, True, "web"), (False, True, "web")]


def test_no_log_has_the_person_nor_their_link(
    world: World, ana: Person, project: Project, caplog: pytest.LogCaptureFixture
) -> None:
    token = unsubscribe_token(LINK_KEY.encode(), ana.id)
    with caplog.at_level(logging.DEBUG, logger="sobreplano"):
        follow(world, ana, project.slug)
        set_alerts(world, ana, answer=answer())
        world.api.post("/alerts/unsubscribe", params={"token": token})
    logged = caplog.text + " ".join(str(record.args) for record in caplog.records)
    for secret in (str(ana.id), ana.id.hex, ana.email, token):
        assert secret not in logged
