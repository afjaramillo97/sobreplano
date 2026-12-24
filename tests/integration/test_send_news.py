"""Integration: a news reaches once who asked for its topic, never as a second email of the day."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from factories import add_price, add_run, add_unit_type
from sqlalchemy import text
from sqlalchemy.orm import Session
from town import HOLIDAY, MONDAY, SUNDAY, TUESDAY, Town

from sobreplano.application.following import whole_catalog
from sobreplano.application.send_news import NewsPlan, NewsReport, SendNews, may_leave
from sobreplano.domain.alerts import AlertFrequency, AlertPreferences, PauseReason
from sobreplano.domain.catalog import Project
from sobreplano.domain.changes import state_of
from sobreplano.domain.errors import DomainValidationError, NewsError
from sobreplano.domain.news import News, parse_news
from sobreplano.infrastructure.db.alert_recipient_query import SqlAlertRecipientQuery
from sobreplano.infrastructure.db.catalog_change_repository import SqlAlertSendRepository
from sobreplano.infrastructure.db.follow_repository import SqlFollowRepository
from sobreplano.infrastructure.db.price_observation_repository import (
    SqlPriceObservationRepository,
)
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.db.regulation_search import SqlRegulationCatalog
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday
from sobreplano.interface.cli.send_news import read_news

pytestmark = pytest.mark.integration

FRONT = "---\ntitle: Novedad\nsource: Decreto 1\nsource_url: https://example.gov.co/d\n"
SUBSIDY = parse_news("2026-01-19-subsidy", f"{FRONT}---\n\nAbrió un programa.\n")
WAGE = parse_news("2026-01-19-wage", f"{FRONT}wage_year: 2099\n---\n\nSubió el tope.\n")
MORNING = MONDAY.replace(hour=15)  # 10:23 in Bogotá, after the alerts


def news_of(town: Town) -> SendNews:
    session = town.session
    return SendNews(
        recipients=SqlAlertRecipientQuery(session),
        follows=SqlFollowRepository(session),
        changes=town.changes,
        sends=SqlAlertSendRepository(session),
        listings=SqlProjectListingQuery(session),
        wages=SqlRegulationCatalog(session),
        is_holiday=is_colombian_holiday,
        mailer=town,
        link_key=b"key",
        commit=town.commit,
    )


def asks(
    town: Town, email: str, *projects: Project, subsidy: bool = False, wage: bool = False
) -> UUID:
    user = town.person(email, *projects)
    chosen = AlertPreferences(subsidy=subsidy, wage=wage, frequency=AlertFrequency.DAILY)
    town.preferences.save(user, chosen)
    return user


def test_only_who_asked_for_the_topic_and_only_once(town: Town) -> None:
    asks(town, "subsidy@example.com", subsidy=True)
    asks(town, "wage@example.com", wage=True)
    asks(town, "neither@example.com")
    town.person("never-chose@example.com")
    asks(town, "bounced@example.com", subsidy=True)
    town.preferences.pause("bounced@example.com", PauseReason.BOUNCE)
    news = news_of(town)
    assert news.plan(SUBSIDY, MORNING) == NewsPlan(ready=1, already=0, later=0)
    assert town.emails == []
    assert news(SUBSIDY, MORNING) == NewsReport(sent=1, failed=0, later=0)
    assert town.to() == ["subsidy@example.com"]
    assert town.commits_before_sending == [1]
    assert "/alertas/baja/#" in town.emails[0].text and town.emails[0].headers
    assert news(SUBSIDY, MORNING + timedelta(days=1)) == NewsReport(0, 0, 0)
    assert news.plan(SUBSIDY, MORNING) == NewsPlan(ready=0, already=1, later=0)


def test_who_got_the_alerts_that_day_gets_the_news_on_another(town: Town) -> None:
    asks(town, "ana@example.com", town.velvet, subsidy=True)
    asks(town, "luis@example.com", subsidy=True)
    town.change(MONDAY - timedelta(hours=1), 310, 298)
    assert town.run(MONDAY).sent == 1
    town.emails.clear()
    news = news_of(town)
    assert news.plan(SUBSIDY, MORNING) == NewsPlan(ready=1, already=0, later=1)
    assert news(SUBSIDY, MORNING) == NewsReport(sent=1, failed=0, later=1)
    assert news(SUBSIDY, TUESDAY.replace(hour=15)) == NewsReport(sent=1, failed=0, later=0)
    assert town.to() == ["luis@example.com", "ana@example.com"]


@pytest.mark.parametrize(
    ("moment", "leaves"),
    [
        (MONDAY, False),  # 9:23: the alerts are leaving
        (datetime(2026, 1, 19, 14, 59, tzinfo=UTC), False),  # Monday, 9:59
        (datetime(2026, 1, 19, 15, 0, tzinfo=UTC), True),
        (SUNDAY.replace(hour=15), False),
        (HOLIDAY.replace(hour=15), False),
        (datetime(2026, 1, 17, 19, 59, tzinfo=UTC), True),  # Saturday, 14:59
        (datetime(2026, 1, 17, 20, 0, tzinfo=UTC), False),
        (datetime(2026, 1, 20, 0, 0, tzinfo=UTC), False),  # Monday, 19:00
    ],
)
def test_it_leaves_only_in_its_hours(town: Town, moment: datetime, leaves: bool) -> None:
    asks(town, "ana@example.com", subsidy=True)
    assert may_leave(moment, is_colombian_holiday) is leaves
    if leaves:
        assert news_of(town)(SUBSIDY, moment).sent == 1
    else:
        with pytest.raises(NewsError):
            news_of(town)(SUBSIDY, moment)
        assert town.emails == [] and town.commits == 0


def test_a_refused_email_does_not_stop_the_others(town: Town) -> None:
    for name in ("ana", "luis"):
        asks(town, f"{name}@example.com", subsidy=True)
    town.refuse = "ana@example.com"
    assert news_of(town)(SUBSIDY, MORNING) == NewsReport(sent=1, failed=1, later=0)


def test_the_wage_must_be_loaded_before_anything_is_claimed(town: Town) -> None:
    asks(town, "ana@example.com", town.velvet, wage=True)
    with pytest.raises(NewsError, match="2099"):
        news_of(town)(WAGE, MORNING)
    with pytest.raises(NewsError, match="2099"):
        news_of(town).sample(WAGE)
    assert town.commits == 0 and town.emails == []


def test_the_wage_says_which_followed_projects_are_under_the_new_cap(
    session: Session, town: Town
) -> None:
    unit = add_unit_type(town.catalog, town.velvet, "A", "62.00")
    add_run(session, town.developer, 1)
    add_price(SqlPriceObservationRepository(session), unit, 1, 300_000_000)
    [listing] = [
        p for p in whole_catalog(SqlProjectListingQuery(session)) if p.id == town.velvet.id
    ]
    photo = state_of(listing, date(2026, 10, 1))
    told = tuple(replace(u, told_price_cop=300_000_000) for u in photo.units)
    town.changes.save_photos([replace(photo, units=told)])
    asks(town, "follows@example.com", town.velvet, wage=True)
    asks(town, "nothing@example.com", wage=True)
    # 150 SMMLV of 2,100,000 are 315 million: Velvet is under them.
    session.execute(
        text(
            "INSERT INTO minimum_wages (year, amount_cop, decree, source_url)"
            " VALUES (2099, 2100000, 'Decreto 1', 'https://example.gov.co/d')"
        )
    )
    assert news_of(town)(WAGE, MORNING).sent == 2
    follows, nothing = sorted(town.emails, key=lambda email: email.to or "")
    words = follows.text.replace("\u00a0", " ")
    assert "tope VIS de 2099: $ 315.000.000" in words
    assert "Quedan bajo el tope:\n- Velvet, desde $ 300.000.000" in words
    assert "Lo que sigues" not in nothing.text
    assert news_of(town).sample(WAGE).subject == "[Muestra] Novedad"


def test_a_name_from_outside_never_builds_a_path(tmp_path: Path) -> None:
    (tmp_path / "2026-01-19-subsidy.es.md").write_text(f"{FRONT}---\n\nHola.\n", encoding="utf-8")
    news: News = read_news(tmp_path, "2026-01-19-subsidy")
    assert news.body == "Hola."
    for name in ("../2026-01-19-subsidy", "2026-01-20-subsidy", ""):
        with pytest.raises(DomainValidationError, match="there is no news"):
            read_news(tmp_path, name)
