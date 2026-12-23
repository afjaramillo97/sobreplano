"""POST /events: add one to a daily total, of a project (SPEC 16) or of the site (SPEC 17a).

Only the total is kept: no IP, user agent, referrer nor identifier, here or in the logs.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from sobreplano.domain.accounts import PromptReason
from sobreplano.domain.events import EventKind, SiteEventKind
from sobreplano.interface.advisor_composition import today_in_bogota
from sobreplano.interface.api.dependencies import (
    ProjectEventRepositoryDep,
    SessionDep,
    SiteEventRepositoryDep,
)
from sobreplano.interface.api.rate_limit import EventRateLimitDep

router = APIRouter(tags=["events"])

MAX_BODY_BYTES = 256


class EventIn(BaseModel):
    """What was seen or clicked, and of which project."""

    model_config = ConfigDict(extra="forbid")

    project: Annotated[
        str, StringConstraints(max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    ]
    kind: EventKind


class SiteEventIn(BaseModel):
    """An invitation to open an account that was shown, and why.

    The other totals of the site are counted by POST /me, never on the browser's word.
    """

    model_config = ConfigDict(extra="forbid")

    site: Literal[SiteEventKind.AUTH_PROMPT]
    detail: PromptReason


def require_small_body(request: Request) -> None:
    """Refuse a body that does not declare its size or is over the limit (413)."""
    length = request.headers.get("content-length", "")
    if not length.isdigit() or int(length) > MAX_BODY_BYTES:
        raise HTTPException(413, detail="body too large")


@router.post("/events", status_code=204, dependencies=[Depends(require_small_body)])
def count_event(
    _rate_limit: EventRateLimitDep,
    body: EventIn | SiteEventIn,
    events: ProjectEventRepositoryDep,
    site_events: SiteEventRepositoryDep,
    session: SessionDep,
) -> None:
    """Count one event today (Bogotá); 404 when its project does not exist."""
    today = today_in_bogota().date()
    if isinstance(body, SiteEventIn):
        site_events.count(body.site, body.detail, today)
    elif not events.count(body.project, body.kind, today):
        raise HTTPException(404, detail="project not found")
    session.commit()
