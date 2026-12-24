"""What an account follows and is told (SPEC 17b): /me/follows, /me/searches, /me/alerts.

The person always comes from the token, except in /alerts/unsubscribe, where it comes from the
signed link of an email. Nothing here is logged.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from sobreplano.application.consents import GiveAccountPermission
from sobreplano.application.following import (
    AlertPermission,
    ChoosePreferences,
    FoundSearch,
    SaveSearch,
    Unsubscribe,
    alert_permission,
    searches_of,
)
from sobreplano.domain.alert_links import read_unsubscribe_token
from sobreplano.domain.alerts import AlertFrequency, AlertPreferences, PauseReason
from sobreplano.domain.catalog import Municipality
from sobreplano.domain.changes import Change, ChangeKind
from sobreplano.domain.consent import ALERTS, ConsentChannel, ConsentEvent, SubjectKind
from sobreplano.domain.errors import (
    AccountLimitError,
    ConsentRejectedError,
    DomainValidationError,
)
from sobreplano.domain.search import Q_MAX_LENGTH, SearchCriteria
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.api.auth import unauthorized
from sobreplano.interface.api.dependencies import (
    AccountRepositoryDep,
    AlertPreferencesDep,
    CatalogChangesDep,
    ConsentRepositoryDep,
    FollowRepositoryDep,
    ListingQueryDep,
    SavedSearchRepositoryDep,
    SessionDep,
)
from sobreplano.interface.api.rate_limit import ConsentRateLimitDep
from sobreplano.interface.api.routes.me import IdentityDep, Version

router = APIRouter(tags=["account"])


def account_holder(identity: IdentityDep, accounts: AccountRepositoryDep) -> UUID:
    """The id of whoever signed in, once they have an account: 404 before the last screen."""
    if accounts.get(identity.user_id) is None:
        if accounts.user(identity.user_id) is None:
            raise unauthorized()
        raise HTTPException(404, detail="account not finished")
    return identity.user_id


AccountHolderDep = Annotated[UUID, Depends(account_holder)]
Slug = Annotated[str, Path(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)]


class ChangeOut(BaseModel):
    """One change of a project; the unit type fields only when it is about one."""

    day: date
    kind: ChangeKind
    unit: str | None
    area_m2: Decimal | None
    old_price_cop: int | None
    new_price_cop: int | None


class FollowOut(BaseModel):
    """A followed project and the last thing that changed in it."""

    slug: str
    followed_at: datetime
    last_change: ChangeOut | None


class FollowsOut(BaseModel):
    """The followed projects, the last one first."""

    follows: list[FollowOut]


class SearchFilters(BaseModel):
    """The filters of the site's search, without the order nor the map."""

    model_config = ConfigDict(extra="forbid")

    q: Annotated[str, StringConstraints(max_length=Q_MAX_LENGTH)] = ""
    municipalities: Annotated[tuple[Municipality, ...], Field(max_length=len(Municipality))] = ()
    developer: str | None = None
    price_min: int | None = None
    price_max: int | None = None
    bedrooms_min: int | None = None
    bathrooms_min: int | None = None
    area_min: int | None = None
    area_max: int | None = None
    launch: bool = False
    vis: bool = False


class SaveSearchIn(BaseModel):
    """A search and the name the person gave it."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(max_length=200, strip_whitespace=True)]
    filters: SearchFilters


class LatestMatchOut(BaseModel):
    """The newest project a search has found since it was saved."""

    slug: str
    found_at: datetime


class SearchOut(BaseModel):
    """A saved search, how many projects it finds today and the newest one."""

    id: UUID
    name: str
    filters: SearchFilters
    matching: int
    latest_match: LatestMatchOut | None
    created_at: datetime


class SearchesOut(BaseModel):
    """The saved searches, the last one first."""

    searches: list[SearchOut]


class AlertAnswerIn(BaseModel):
    """A yes or a no to the notice of the emails, as it was shown."""

    model_config = ConfigDict(extra="forbid")

    granted: bool
    purpose_version: Version
    notice_version: Version
    notice_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    policy_version: Version
    locale: Literal["es", "en"]


class AlertChoices(BaseModel):
    """What to tell and how often."""

    model_config = ConfigDict(extra="forbid")

    projects: bool
    searches: bool
    subsidy: bool
    wage: bool
    frequency: AlertFrequency


class SetAlertsIn(AlertChoices):
    """The choices and, if the person has just given it, their answer to the notice."""

    answer: AlertAnswerIn | None = None
    resume: bool = False  # send again after a bounce or a complaint


class AlertsOut(AlertChoices):
    """The choices, the permission they depend on, and why the emails stopped, if they did."""

    permission: AlertPermission
    paused_reason: PauseReason | None


class UnsubscribedOut(BaseModel):
    """The emails are off."""

    unsubscribed: Literal[True] = True


# Projects


@router.get("/me/follows")
def read_follows(
    user_id: AccountHolderDep,
    follows: FollowRepositoryDep,
    changes: CatalogChangesDep,
) -> FollowsOut:
    """The followed projects with their last change, never one that was held back."""
    followed = follows.followed(user_id)
    slugs = follows.slugs(list(followed))
    latest = changes.latest(list(followed))
    return FollowsOut(
        follows=[
            FollowOut(
                slug=slugs[project_id],
                followed_at=since,
                last_change=_change(latest[project_id].change) if project_id in latest else None,
            )
            for project_id, since in followed.items()
        ]
    )


@router.put("/me/follows/{slug}", status_code=204)
def follow(
    user_id: AccountHolderDep, slug: Slug, follows: FollowRepositoryDep, session: SessionDep
) -> None:
    """Follow a project, in any status. 404: no such project; 409: too many followed."""
    try:
        found = follows.follow(user_id, slug)
    except AccountLimitError as error:
        raise HTTPException(409, detail=str(error)) from error
    if not found:
        raise HTTPException(404, detail="project not found")
    session.commit()


@router.delete("/me/follows/{slug}", status_code=204)
def unfollow(
    user_id: AccountHolderDep, slug: Slug, follows: FollowRepositoryDep, session: SessionDep
) -> None:
    """Stop following a project; the same answer if it was not followed."""
    follows.unfollow(user_id, slug)
    session.commit()


# Searches


@router.get("/me/searches")
def read_searches(
    user_id: AccountHolderDep, searches: SavedSearchRepositoryDep, listings: ListingQueryDep
) -> SearchesOut:
    """The saved searches."""
    return SearchesOut(searches=[_search(s) for s in searches_of(searches, listings, user_id)])


@router.post("/me/searches", status_code=201)
def save_search(
    user_id: AccountHolderDep,
    body: SaveSearchIn,
    searches: SavedSearchRepositoryDep,
    listings: ListingQueryDep,
    session: SessionDep,
) -> SearchOut:
    """Save a search. 422: a filter out of range, or none; 409: too many saved."""
    try:
        criteria = SearchCriteria(**body.filters.model_dump())
        saved = SaveSearch(searches, listings)(user_id, body.name, criteria)
    except DomainValidationError as error:
        raise HTTPException(422, detail=str(error)) from error
    except AccountLimitError as error:
        raise HTTPException(409, detail=str(error)) from error
    session.commit()
    return _search(saved)


@router.delete("/me/searches/{search_id}", status_code=204)
def delete_search(
    user_id: AccountHolderDep,
    search_id: UUID,
    searches: SavedSearchRepositoryDep,
    session: SessionDep,
) -> None:
    """Delete a search; 404 if the account has no such search."""
    if not searches.delete(user_id, search_id):
        raise HTTPException(404, detail="search not found")
    session.commit()


# Emails


@router.get("/me/alerts")
def read_alerts(
    user_id: AccountHolderDep, preferences: AlertPreferencesDep, consents: ConsentRepositoryDep
) -> AlertsOut:
    """What the person chose; the defaults if they never did."""
    chosen = preferences.get(user_id) or AlertPreferences()
    return _alerts(chosen, alert_permission(consents, user_id))


@router.put("/me/alerts")
def set_alerts(
    user_id: AccountHolderDep,
    body: SetAlertsIn,
    preferences: AlertPreferencesDep,
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> AlertsOut:
    """Save the choices and the answer to the notice, both or neither.

    422 when the notice is not the published one.
    """
    if body.answer is not None:
        try:
            GiveAccountPermission(consents)(user_id, _answer(user_id, body.answer))
        except (ConsentRejectedError, DomainValidationError) as error:
            raise HTTPException(422, detail=str(error)) from error
    chosen = AlertPreferences(
        projects=body.projects,
        searches=body.searches,
        subsidy=body.subsidy,
        wage=body.wage,
        frequency=body.frequency,
    )
    saved = ChoosePreferences(preferences)(
        user_id, chosen, resume=body.resume, now=datetime.now(UTC)
    )
    session.commit()
    return _alerts(saved, alert_permission(consents, user_id))


@router.post("/alerts/unsubscribe")
def unsubscribe(
    _rate_limit: ConsentRateLimitDep,
    request: Request,
    token: Annotated[str, Query(max_length=200)],
    consents: ConsentRepositoryDep,
    session: SessionDep,
) -> UnsubscribedOut:
    """Stop the emails at once, without signing in (RFC 8058: the mail client posts here).

    The token is in the URL because that is the one the client calls; the body is not read.
    The answer is the same for an account that was deleted or had already left. 422 for a token
    that is not ours.
    """
    settings: Settings = request.app.state.settings
    if settings.alert_link_key is None or not settings.alert_link_key.get_secret_value():
        raise HTTPException(503, detail="service unavailable")
    user_id = read_unsubscribe_token(settings.alert_link_key.get_secret_value().encode(), token)
    if user_id is None:
        raise HTTPException(422, detail="the link is not valid")
    Unsubscribe(consents)(user_id)
    session.commit()
    return UnsubscribedOut()


def _change(change: Change) -> ChangeOut:
    return ChangeOut.model_validate(change, from_attributes=True)


def _search(found: FoundSearch) -> SearchOut:
    search = found.search
    assert search.created_at is not None  # noqa: S101 (set by the database)
    return SearchOut(
        id=search.id,
        name=search.name,
        filters=SearchFilters.model_validate(vars(search.criteria)),
        matching=found.matching,
        latest_match=(
            LatestMatchOut(slug=found.latest[0], found_at=found.latest[1]) if found.latest else None
        ),
        created_at=search.created_at,
    )


def _alerts(chosen: AlertPreferences, permission: AlertPermission) -> AlertsOut:
    return AlertsOut(
        projects=chosen.projects,
        searches=chosen.searches,
        subsidy=chosen.subsidy,
        wage=chosen.wage,
        frequency=chosen.frequency,
        permission=permission,
        paused_reason=chosen.paused_reason,
    )


def _answer(user_id: UUID, body: AlertAnswerIn) -> ConsentEvent:
    return ConsentEvent(
        subject_ref=user_id,
        subject_kind=SubjectKind.USER,
        purpose_code=ALERTS,
        purpose_version=body.purpose_version,
        granted=body.granted,
        # The use case copies the real one from the account.
        age_confirmed=body.granted,
        notice_version=body.notice_version,
        notice_hash=body.notice_hash,
        policy_version=body.policy_version,
        channel=ConsentChannel.WEB,
        locale=body.locale,
    )
