"""Unit tests for deleting Langfuse traces in batches, within a budget of requests."""

from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from uuid import uuid4

from sobreplano.infrastructure.advisor.trace_deletion import (
    MAX_IDS_PER_REQUEST,
    TraceDeleter,
    TraceRef,
)
from sobreplano.interface.cli.advisor_cleanup import without_traces

CUTOFF = datetime(2026, 12, 13, tzinfo=UTC)


class FakeTraceApi:
    """Traces by session, and every delete request it was sent."""

    def __init__(self, traces: dict[str | None, list[str]]) -> None:
        self.traces_by_session = traces
        self.requests: list[list[str]] = []

    def traces(self, *, session_id: str | None, before: datetime | None) -> Iterator[TraceRef]:
        for session, ids in self.traces_by_session.items():
            if session_id is None or session == session_id:
                yield from (TraceRef(trace_id, session) for trace_id in ids)

    def delete(self, trace_ids: Sequence[str]) -> None:
        assert len(trace_ids) <= MAX_IDS_PER_REQUEST
        self.requests.append(list(trace_ids))


def test_a_conversations_traces_go_in_one_request() -> None:
    api = FakeTraceApi({"a": ["a1", "a2"], "b": ["b1"], "c": ["c1"]})
    result = TraceDeleter(api).delete_sessions(["a", "b"])
    assert api.requests == [["a1", "a2", "b1"]]
    assert (result.deleted, result.requests, result.finished) == (3, 1, True)
    assert result.done_sessions == ["a", "b"]


def test_a_conversation_without_traces_is_done() -> None:
    result = TraceDeleter(FakeTraceApi({})).delete_sessions(["a"])
    assert result.done_sessions == ["a"] and result.requests == 0


def test_the_budget_stops_the_run_and_only_finished_conversations_are_done() -> None:
    many = [f"a{i}" for i in range(MAX_IDS_PER_REQUEST + 5)]
    api = FakeTraceApi({"a": many, "b": ["b1"]})
    result = TraceDeleter(api, max_requests=1).delete_sessions(["b", "a"])
    assert len(api.requests) == 1
    assert result.done_sessions == ["b"]  # a still has 6 traces
    assert (result.deleted, result.left, result.finished) == (MAX_IDS_PER_REQUEST, 6, False)


def test_the_purge_keeps_the_conversations_still_alive() -> None:
    api = FakeTraceApi({"old": ["o1"], "alive": ["l1"], None: ["e1"]})
    result = TraceDeleter(api).purge_before(CUTOFF, keep_sessions=["alive"])
    assert api.requests == [["o1", "e1"]]
    assert result.deleted == 2


def test_a_dry_purge_counts_and_deletes_nothing() -> None:
    api = FakeTraceApi({"old": ["o1", "o2"]})
    result = TraceDeleter(api).purge_before(CUTOFF, [], dry_run=True)
    assert api.requests == [] and result.left == 2


def test_the_cleanup_deletes_only_conversations_left_without_traces() -> None:
    done, waiting = uuid4(), uuid4()
    many = [f"w{i}" for i in range(MAX_IDS_PER_REQUEST + 1)]
    api = FakeTraceApi({str(done): ["d1"], str(waiting): many})
    deleter = TraceDeleter(api, max_requests=1)
    assert without_traces([done, waiting], deleter) == [done]


def test_without_tracing_every_conversation_goes() -> None:
    inactive = [uuid4(), uuid4()]
    assert without_traces(inactive, None) == inactive
