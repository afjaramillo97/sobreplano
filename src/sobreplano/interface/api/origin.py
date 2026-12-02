"""Origin check (SPEC 12): only the Cloudflare Worker may call the API, and it names the client."""

import hmac
import ipaddress

from fastapi import HTTPException, Request

from sobreplano.infrastructure.settings import Settings

ORIGIN_SECRET_HEADER = "x-origin-secret"  # noqa: S105 - a header name, not a secret


def require_origin(request: Request) -> None:
    """Refuse a request that did not come through the Worker; keep the client IP it sent.

    Runs before every other dependency of every route. Without an origin secret in the
    settings it checks nothing. The IP is stored in request.state.client_ip for the rate
    limiter.

    Raises:
        HTTPException: 403 when X-Origin-Secret is missing or wrong; 400 when the secret is
            right but the client IP header is missing or not an IP.
    """
    settings: Settings = request.app.state.settings
    if settings.origin_secret is None:
        return
    expected = settings.origin_secret.get_secret_value().encode()
    received = request.headers.get(ORIGIN_SECRET_HEADER, "").encode()
    # Constant time: a plain == leaks how many leading bytes matched.
    if not hmac.compare_digest(received, expected):
        raise HTTPException(403, detail="forbidden")
    if settings.client_ip_header is None:
        return
    try:
        ip = ipaddress.ip_address(request.headers.get(settings.client_ip_header, "").strip())
    except ValueError as error:
        raise HTTPException(400, detail="invalid client ip") from error
    request.state.client_ip = str(ip)


def verified_client_ip(request: Request) -> str | None:
    """The client IP that require_origin accepted for this request, if any."""
    ip: str | None = getattr(request.state, "client_ip", None)
    return ip


def check_startup(settings: Settings) -> None:
    """Refuse a production setup that would hash IPs with the development key.

    Raises:
        RuntimeError: if the origin secret is set but empty, or set without RATE_LIMIT_KEY.
    """
    if settings.origin_secret is None:
        return
    if not settings.origin_secret.get_secret_value():
        raise RuntimeError("ORIGIN_SECRET is set but empty")
    if settings.rate_limit_key is None or not settings.rate_limit_key.get_secret_value():
        raise RuntimeError("ORIGIN_SECRET is set without RATE_LIMIT_KEY")
