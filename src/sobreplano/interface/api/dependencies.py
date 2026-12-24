"""Request-scoped dependencies: database session, read queries, consents and the advisor."""

from collections.abc import Callable, Generator, Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from sobreplano.application.ask_advisor import AskAdvisor
from sobreplano.domain.ports import (
    AccountDataRepository,
    AccountRepository,
    AlertPreferencesRepository,
    CatalogChangeRepository,
    ConsentRepository,
    FollowRepository,
    ProjectEventRepository,
    ProjectListingQuery,
    RegulationCatalog,
    SavedSearchRepository,
    SiteEventRepository,
)
from sobreplano.infrastructure.advisor.checkpointer import open_checkpointer
from sobreplano.infrastructure.db.account_data_repository import SqlAccountDataRepository
from sobreplano.infrastructure.db.account_repository import SqlAccountRepository
from sobreplano.infrastructure.db.catalog_change_repository import SqlCatalogChangeRepository
from sobreplano.infrastructure.db.consent_repository import SqlConsentRepository
from sobreplano.infrastructure.db.follow_repository import (
    SqlAlertPreferencesRepository,
    SqlFollowRepository,
    SqlSavedSearchRepository,
)
from sobreplano.infrastructure.db.project_event_repository import SqlProjectEventRepository
from sobreplano.infrastructure.db.project_listing_query import SqlProjectListingQuery
from sobreplano.infrastructure.db.regulation_search import SqlRegulationCatalog
from sobreplano.infrastructure.db.site_event_repository import SqlSiteEventRepository
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.advisor_composition import build_ask_advisor


def get_session(request: Request) -> Iterator[Session]:
    """Open one session per request from the app's sessionmaker. Never commits.

    The routes that write on it (POST /advisor/chat, /consents, /events, /me* and
    /alerts/unsubscribe) commit themselves; the stream opens its own session (get_advisor_opener).
    """
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    with session_factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_project_listing_query(session: SessionDep) -> ProjectListingQuery:
    """Listing query bound to the request's session."""
    return SqlProjectListingQuery(session)


ListingQueryDep = Annotated[ProjectListingQuery, Depends(get_project_listing_query)]


def get_regulation_catalog(session: SessionDep) -> RegulationCatalog:
    """Regulations catalog bound to the request's session."""
    return SqlRegulationCatalog(session)


RegulationCatalogDep = Annotated[RegulationCatalog, Depends(get_regulation_catalog)]


def get_consent_repository(session: SessionDep) -> ConsentRepository:
    """Consent purposes and events on the request's session."""
    return SqlConsentRepository(session)


ConsentRepositoryDep = Annotated[ConsentRepository, Depends(get_consent_repository)]


def get_project_event_repository(session: SessionDep) -> ProjectEventRepository:
    """Daily totals of views and clicks on the request's session."""
    return SqlProjectEventRepository(session)


ProjectEventRepositoryDep = Annotated[ProjectEventRepository, Depends(get_project_event_repository)]


def get_site_event_repository(session: SessionDep) -> SiteEventRepository:
    """Daily totals of the site on the request's session."""
    return SqlSiteEventRepository(session)


SiteEventRepositoryDep = Annotated[SiteEventRepository, Depends(get_site_event_repository)]


def get_account_repository(session: SessionDep) -> AccountRepository:
    """Accounts and their Supabase Auth users on the request's session."""
    return SqlAccountRepository(session)


AccountRepositoryDep = Annotated[AccountRepository, Depends(get_account_repository)]


def get_account_data_repository(session: SessionDep) -> AccountDataRepository:
    """What an account keeps, on the request's session."""
    return SqlAccountDataRepository(session)


AccountDataRepositoryDep = Annotated[AccountDataRepository, Depends(get_account_data_repository)]


def get_follow_repository(session: SessionDep) -> FollowRepository:
    """Followed projects on the request's session."""
    return SqlFollowRepository(session)


FollowRepositoryDep = Annotated[FollowRepository, Depends(get_follow_repository)]


def get_saved_search_repository(session: SessionDep) -> SavedSearchRepository:
    """Saved searches on the request's session."""
    return SqlSavedSearchRepository(session)


SavedSearchRepositoryDep = Annotated[SavedSearchRepository, Depends(get_saved_search_repository)]


def get_alert_preferences_repository(session: SessionDep) -> AlertPreferencesRepository:
    """What each account wants to be told, on the request's session."""
    return SqlAlertPreferencesRepository(session)


AlertPreferencesDep = Annotated[
    AlertPreferencesRepository, Depends(get_alert_preferences_repository)
]


def get_catalog_change_repository(session: SessionDep) -> CatalogChangeRepository:
    """What changed in the catalog, on the request's session."""
    return SqlCatalogChangeRepository(session)


CatalogChangesDep = Annotated[CatalogChangeRepository, Depends(get_catalog_change_repository)]


def get_ask_advisor(request: Request, session: SessionDep) -> Iterator[AskAdvisor]:
    """The advisor use case on the request's session and its own checkpointer connection.

    The checkpointer connection is opened per request and closed after the response; a pool
    in the lifespan is not worth it at this volume (SPEC 08).
    """
    settings: Settings = request.app.state.settings
    with open_checkpointer(settings.database_url) as checkpointer:
        yield build_ask_advisor(settings, session, checkpointer, source="api")


AskAdvisorDep = Annotated[AskAdvisor, Depends(get_ask_advisor)]


# Opens the advisor on a session and a checkpointer of its own; the caller commits.
AdvisorOpener = Callable[[], AbstractContextManager[tuple[AskAdvisor, Session]]]


def get_advisor_opener(request: Request) -> AdvisorOpener:
    """Opens the advisor use case on a new session and checkpointer, both closed on exit.

    For POST /advisor/chat/stream: its turn runs in a worker thread while the response
    streams, so it never shares the request's session. The session is yielded with the
    use case because the caller commits, also after too many tool rounds.
    """
    settings: Settings = request.app.state.settings
    session_factory: sessionmaker[Session] = request.app.state.session_factory

    @contextmanager
    def open_advisor() -> Generator[tuple[AskAdvisor, Session]]:
        with (
            session_factory() as session,
            open_checkpointer(settings.database_url) as checkpointer,
        ):
            yield build_ask_advisor(settings, session, checkpointer, source="api"), session

    return open_advisor


AdvisorOpenerDep = Annotated[AdvisorOpener, Depends(get_advisor_opener)]
