"""Who makes a request: the bearer token of Supabase Auth, checked before the route runs.

Nothing here logs the token, the user's id nor the reason of a refusal with them.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from sobreplano.domain.accounts import Identity, advisor_allowance
from sobreplano.domain.errors import IdentityUnavailableError, InvalidTokenError
from sobreplano.domain.ports import TokenVerifier
from sobreplano.infrastructure.settings import Settings
from sobreplano.interface.api.dependencies import AccountRepositoryDep

SCHEME = "bearer "


def unauthorized() -> HTTPException:
    """The 401 of a missing, bad or expired token: the site renews it and tries once more."""
    return HTTPException(401, detail="sign in required", headers={"WWW-Authenticate": "Bearer"})


def get_token_verifier(request: Request) -> TokenVerifier | None:
    """The app's verifier, built in the lifespan; None without SUPABASE_URL."""
    verifier: TokenVerifier | None = request.app.state.token_verifier
    return verifier


TokenVerifierDep = Annotated[TokenVerifier | None, Depends(get_token_verifier)]


def verify_bearer(request: Request, verifier: TokenVerifier | None) -> Identity:
    """The identity of the request's bearer token.

    Raises:
        HTTPException: 401 without a good token; 503 when it cannot be checked now.
    """
    header = request.headers.get("authorization", "")
    if not header.lower().startswith(SCHEME):
        raise unauthorized()
    if verifier is None:
        raise HTTPException(503, detail="accounts unavailable")
    try:
        return verifier.verify(header[len(SCHEME) :].strip())
    except InvalidTokenError as error:
        raise unauthorized() from error
    except IdentityUnavailableError as error:
        raise HTTPException(503, detail="accounts unavailable") from error


@dataclass(frozen=True)
class AdvisorCaller:
    """Who asks the advisor: an account, or None for anyone else, and the budget they reach."""

    account: UUID | None
    budget_usd: Decimal


def get_advisor_caller(
    request: Request, verifier: TokenVerifierDep, accounts: AccountRepositoryDep
) -> AdvisorCaller:
    """The account behind the question. With accounts off nobody is asked who they are.

    Someone who signed in but never finished the last screen has no account.

    Raises:
        HTTPException: 401 with a bad or expired token: taking it for an anonymous question
            would spend the IP's without telling. 503 when it cannot be checked now.
    """
    settings: Settings = request.app.state.settings
    account: UUID | None = None
    if settings.accounts_enabled and "authorization" in request.headers:
        user_id = verify_bearer(request, verifier).user_id
        account = user_id if accounts.get(user_id) is not None else None
    allowance = advisor_allowance(
        has_account=account is not None,
        accounts_enabled=settings.accounts_enabled,
        total_usd=settings.advisor_daily_budget_usd,
        anonymous_usd=settings.advisor_anonymous_budget_usd,
    )
    return AdvisorCaller(account, allowance.budget_usd)


AdvisorCallerDep = Annotated[AdvisorCaller, Depends(get_advisor_caller)]
