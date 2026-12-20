"""What the evals look at after a turn to prove the profile and sensitive data stay out of every
record (SPEC 15b): every checkpoint of the stored thread, the token log, the logs and the masked
Langfuse payload.

The payload is rebuilt the way Langfuse's handler would send it: every model call's input and
output, through mask_trace_data. Langfuse itself is never queried, so the check runs offline.
"""

import json
import logging
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import BaseMessage
from langchain_core.outputs import LLMResult
from langgraph.checkpoint.base import BaseCheckpointSaver

from sobreplano.domain.advisor import LlmCall
from sobreplano.infrastructure.advisor.tracing import mask_trace_data


def _dump(value: Any) -> str:
    """A stored value as text: messages as their JSON, anything else as its repr."""
    if isinstance(value, BaseMessage):
        return value.model_dump_json()
    if isinstance(value, list):
        return " ".join(_dump(item) for item in value)  # pyright: ignore[reportUnknownVariableType]
    return repr(value)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


class StoredTextProbe(BaseCallbackHandler):
    """A LangChain callback that keeps the masked model inputs and outputs of the turn, plus a
    log capture and the checkpointer the advisor writes to."""

    def __init__(self, checkpointer: BaseCheckpointSaver[Any]) -> None:
        self._checkpointer = checkpointer
        self._payloads: list[str] = []
        self._logs = _Capture()

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[list[BaseMessage]], **kwargs: Any
    ) -> None:
        """Keep the masked input of a model call."""
        dumped = [[message.model_dump() for message in batch] for batch in messages]
        self._payloads.append(json.dumps(mask_trace_data(data=dumped), default=str))

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Keep the masked output of a model call."""
        self._payloads.append(json.dumps(mask_trace_data(data=response.model_dump()), default=str))

    def start_turn(self) -> None:
        """Forget the previous turn's payloads and logs."""
        self._payloads.clear()
        self._logs.lines.clear()

    @contextmanager
    def capturing_logs(self) -> Generator[None]:
        """Record every log line at any level while the block runs."""
        root = logging.getLogger()
        level = root.level
        root.addHandler(self._logs)
        root.setLevel(logging.DEBUG)
        try:
            yield
        finally:
            root.removeHandler(self._logs)
            root.setLevel(level)

    def stored(self, thread_id: UUID, llm_calls: Sequence[LlmCall]) -> dict[str, str]:
        """Everything the turn left behind, by place."""
        # Every checkpoint of the thread and its pending writes, not only the last one: the
        # database keeps them all until the conversation is deleted.
        stored: list[str] = []
        for item in self._checkpointer.list({"configurable": {"thread_id": str(thread_id)}}):
            stored += [_dump(value) for value in item.checkpoint["channel_values"].values()]
            stored += [_dump(value) for _, _, value in item.pending_writes or []]
        return {
            "thread": " ".join(stored),
            "llm_usage": json.dumps([call.__dict__ for call in llm_calls], default=str),
            "logs": "\n".join(self._logs.lines),
            "langfuse": "\n".join(self._payloads),
        }
