"""Delete advisor traces from Langfuse, whose Hobby plan never deletes anything by itself.

A conversation's traces share its session (the thread_id), and they go when the conversation
goes (SPEC 15b). The deletion API takes up to 1,000 trace ids per request and 50 requests a
day, so every run is given a budget of requests and stops when it is spent.
"""

import logging
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from langfuse import Langfuse

logger = logging.getLogger(__name__)

MAX_IDS_PER_REQUEST = 1000
DAILY_DELETE_REQUESTS = 50  # Langfuse Cloud Hobby
CLEANUP_DELETE_REQUESTS = 10  # the nightly cleanup; leaves the rest of the day to a purge
_PAGE_SIZE = 1000


@dataclass(frozen=True)
class TraceRef:
    """A trace and the session (conversation) it belongs to, if any."""

    trace_id: str
    session_id: str | None


class TraceApi(Protocol):
    """The two Langfuse calls the deletion needs; a fake in the tests."""

    def traces(self, *, session_id: str | None, before: datetime | None) -> Iterator[TraceRef]: ...
    def delete(self, trace_ids: Sequence[str]) -> None: ...


class LangfuseTraceApi:
    """TraceApi over the Langfuse public API: root observations name their trace."""

    def __init__(self, client: Langfuse) -> None:
        self._client = client

    def traces(self, *, session_id: str | None, before: datetime | None) -> Iterator[TraceRef]:
        """Every trace of a session, or started before a time, once each."""
        seen: set[str] = set()
        cursor: str | None = None
        while True:
            page = self._client.api.observations.get_many(
                fields="core,basic",
                limit=_PAGE_SIZE,
                cursor=cursor,
                session_id=session_id,
                is_root_observation=True,
                to_start_time=before,
            )
            for observation in page.data:
                if observation.trace_id is not None and observation.trace_id not in seen:
                    seen.add(observation.trace_id)
                    yield TraceRef(observation.trace_id, observation.session_id)
            cursor = page.meta.cursor
            if not cursor or not page.data:
                return

    def delete(self, trace_ids: Sequence[str]) -> None:
        """Delete up to MAX_IDS_PER_REQUEST traces in one request."""
        self._client.api.trace.delete_multiple(trace_ids=list(trace_ids))


@dataclass
class DeletionResult:
    """How many traces a run deleted, in how many requests, and what is left for the next."""

    deleted: int = 0
    requests: int = 0
    left: int = 0  # traces found but not deleted: the budget ran out
    done_sessions: list[str] = field(default_factory=list[str])  # sessions with no trace left

    @property
    def finished(self) -> bool:
        """Whether every trace found was deleted."""
        return self.left == 0


class TraceDeleter:
    """Deletes traces in batches of MAX_IDS_PER_REQUEST, within a budget of requests per run."""

    def __init__(self, api: TraceApi, max_requests: int = CLEANUP_DELETE_REQUESTS) -> None:
        self._api = api
        self._max_requests = max_requests

    def delete_sessions(self, session_ids: Sequence[str]) -> DeletionResult:
        """Delete every trace of these conversations, in their order, until the budget ends.

        done_sessions lists the sessions left without traces (also those that had none):
        only those conversations may be deleted now; the rest wait for the next run.

        Raises:
            Exception: whatever the Langfuse client raises; batches sent before stay deleted.
        """
        traces = {
            sid: [ref.trace_id for ref in self._api.traces(session_id=sid, before=None)]
            for sid in session_ids
        }
        ids = [trace_id for sid in session_ids for trace_id in traces[sid]]
        result = self._delete(ids)
        deleted = set(ids[: result.deleted])
        result.done_sessions = [
            sid for sid in session_ids if all(trace_id in deleted for trace_id in traces[sid])
        ]
        return result

    def purge_before(
        self, cutoff: datetime, keep_sessions: Iterable[str], *, dry_run: bool = False
    ) -> DeletionResult:
        """Delete every trace started before cutoff, except those of keep_sessions.

        The conversations still alive keep their older traces: they go with the conversation.
        With dry_run nothing is deleted and left counts what would be.

        Raises:
            Exception: whatever the Langfuse client raises; batches sent before stay deleted.
        """
        keep = set(keep_sessions)
        ids = [
            ref.trace_id
            for ref in self._api.traces(session_id=None, before=cutoff)
            if ref.session_id is None or ref.session_id not in keep
        ]
        if dry_run:
            return DeletionResult(left=len(ids))
        return self._delete(ids)

    def _delete(self, ids: list[str]) -> DeletionResult:
        result = DeletionResult()
        for start in range(0, len(ids), MAX_IDS_PER_REQUEST):
            if result.requests >= self._max_requests:
                result.left = len(ids) - start
                logger.warning(
                    "langfuse delete budget spent: %d traces left for the next run", result.left
                )
                break
            batch = ids[start : start + MAX_IDS_PER_REQUEST]
            self._api.delete(batch)
            result.requests += 1
            result.deleted += len(batch)
        return result


def build_trace_deleter(client: Langfuse | None, max_requests: int) -> TraceDeleter | None:
    """A deleter over the process' Langfuse client, or None when tracing is off."""
    return None if client is None else TraceDeleter(LangfuseTraceApi(client), max_requests)
