"""POST /events: add one to a project's daily total of views or clicks (SPEC 16).

Only the total is kept: no IP, user agent, referrer nor identifier, here or in the logs.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from sobreplano.domain.events import EventKind
from sobreplano.interface.advisor_composition import today_in_bogota
from sobreplano.interface.api.dependencies import ProjectEventRepositoryDep, SessionDep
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


def require_small_body(request: Request) -> None:
    """Refuse a body that does not declare its size or is over the limit (413)."""
    length = request.headers.get("content-length", "")
    if not length.isdigit() or int(length) > MAX_BODY_BYTES:
        raise HTTPException(413, detail="body too large")


@router.post("/events", status_code=204, dependencies=[Depends(require_small_body)])
def count_event(
    _rate_limit: EventRateLimitDep,
    body: EventIn,
    events: ProjectEventRepositoryDep,
    session: SessionDep,
) -> None:
    """Count one view or click of a project today (Bogotá); 404 when it does not exist."""
    if not events.count(body.project, body.kind, today_in_bogota().date()):
        raise HTTPException(404, detail="project not found")
    session.commit()
