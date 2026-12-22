"""Who makes a request: the bearer token of Supabase Auth, checked before the route runs.

Nothing here logs the token, the user's id nor the reason of a refusal with them.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from sobreplano.domain.accounts import Identity
from sobreplano.domain.errors import IdentityUnavailableError, InvalidTokenError
from sobreplano.domain.ports import TokenVerifier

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
