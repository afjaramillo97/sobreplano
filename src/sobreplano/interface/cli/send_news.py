"""Rehearse or send a piece of news of news/ to who asked for its topic (SPEC 17b)."""

import argparse
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from sobreplano.application.send_news import SendNews
from sobreplano.domain.errors import DomainValidationError, MailError, NewsError
from sobreplano.domain.news import News, parse_news
from sobreplano.domain.ports import Mailer
from sobreplano.infrastructure.db.alert_recipient_query import SqlAlertRecipientQuery
from sobreplano.infrastructure.db.catalog_change_repository import (
    SqlAlertSendRepository,
    SqlCatalogChangeRepository,
)
from sobreplano.infrastructure.db.engine import create_db_engine, create_session_factory
from sobreplano.infrastructure.db.follow_repository import SqlFollowRepository
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.db.regulation_search import SqlRegulationCatalog
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday
from sobreplano.infrastructure.settings import Settings, load_settings
from sobreplano.interface.cli.catalog_health import PrintMailer, build_mailer
from sobreplano.interface.cli.send_alerts import build_alert_mailer

FOLDER = Path("news")


def read_news(folder: Path, name: str) -> News:
    """The news called name, such as 2027-01-08-wage.

    Raises:
        DomainValidationError: if there is no such file or its text may not be sent.
    """
    # By the folder's own list: name comes from outside and never builds a path.
    files = {path.name.removesuffix(".es.md"): path for path in folder.glob("*.es.md")}
    if name not in files:
        raise DomainValidationError(f"there is no news called {name!r}")
    return parse_news(name, files[name].read_text(encoding="utf-8"))


def run(
    settings: Settings,
    news: News,
    now: datetime,
    mailer: Mailer,
    *,
    apply: bool,
    out: Callable[[str], None],
) -> int:
    """Send it with apply, else count who would get it and mail the sample; 0 if all went well.

    The mode of the alerts does not matter here: the text is reviewed and somebody approves it.
    """
    if settings.alert_link_key is None:
        raise MailError("ALERT_LINK_KEY is not set: the emails would have no way out")
    engine = create_db_engine(settings.database_url, null_pool=True)
    try:
        with create_session_factory(engine)() as session:
            send_news = SendNews(
                recipients=SqlAlertRecipientQuery(session),
                follows=SqlFollowRepository(session),
                changes=SqlCatalogChangeRepository(session),
                sends=SqlAlertSendRepository(session),
                listings=SqlProjectListingQuery(session),
                wages=SqlRegulationCatalog(session),
                is_holiday=is_colombian_holiday,
                mailer=mailer,
                link_key=settings.alert_link_key.get_secret_value().encode(),
                commit=session.commit,
            )
            out(f"{news.name}: {news.title}")
            if not apply:
                mailer.send(send_news.sample(news))
                plan = send_news.plan(news, now)
                out(f"would get it now: {plan.ready}; already have it: {plan.already}")
                out(f"got another email today, so another day: {plan.later}")
                return 0
            report = send_news(news, now)
    finally:
        engine.dispose()
    out(f"sent: {report.sent}; failed: {report.failed}")
    if report.later:
        out(f"got another email today: {report.later}. Run it again on another day for them")
    return 1 if report.failed else 0


def send(
    settings: Settings,
    folder: Path,
    name: str,
    now: datetime,
    *,
    apply: bool,
    out: Callable[[str], None],
) -> int:
    """What the maintenance Lambda runs: the sample goes to the owner, the news to who asked.

    A news that may not be sent is a line and a 1, not an exception.
    """
    try:
        news = read_news(folder, name)
        mailer = build_alert_mailer(settings) if apply else build_mailer(settings)
        return run(settings, news, now, mailer, apply=apply, out=out)
    except (DomainValidationError, NewsError, MailError) as error:
        out(f"not sent: {error}")
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Print the sample and who would get it, or send it; exits 2 on bad configuration."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("news", help="the file's name without .es.md, such as 2027-01-08-wage")
    parser.add_argument("--send", action="store_true", help="send it instead of printing it")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValidationError as error:
        print(f"bad configuration: {error}")
        return 2
    now = datetime.now(UTC)
    try:
        if args.send:
            return send(settings, FOLDER, args.news, now, apply=True, out=print)
        news = read_news(FOLDER, args.news)
        return run(settings, news, now, PrintMailer(), apply=False, out=print)
    except (DomainValidationError, NewsError, MailError, SQLAlchemyError) as error:
        print(f"not sent: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
