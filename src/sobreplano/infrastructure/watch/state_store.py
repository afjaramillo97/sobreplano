"""state.json of the corpus watch (SPEC 15c): read and written as a plain file.

The workflow checks out the regulation-watch branch into a folder, the CLI reads and writes
state.json there, and the workflow commits it. A missing file is a first run.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

from sobreplano.domain.watch_state import RunState, SourceState

FORMAT_VERSION = 1


class JsonWatchState:
    """WatchState over one JSON file, written atomically (temporary file, then rename)."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> RunState:
        """The stored state, or an empty one if the file does not exist.

        Raises:
            ValueError: if the file is not a state of this format.
        """
        if not self._path.exists():
            return RunState()
        data = json.loads(self._path.read_text(encoding="utf-8"))
        if data.get("format") != FORMAT_VERSION:
            raise ValueError(f"{self._path}: unknown state format {data.get('format')!r}")
        return RunState(
            last_run=_date(data.get("last_run")),
            sources={name: _source(raw) for name, raw in data.get("sources", {}).items()},
            seen={key: date.fromisoformat(day) for key, day in data.get("seen", {}).items()},
            wage_year_proposed=data.get("wage_year_proposed"),
        )

    def save(self, state: RunState) -> None:
        """Write the state, keys sorted, so a commit shows only what changed."""
        data: dict[str, Any] = {
            "format": FORMAT_VERSION,
            "last_run": state.last_run.isoformat() if state.last_run else None,
            "wage_year_proposed": state.wage_year_proposed,
            "sources": {
                name: {
                    "last_success": s.last_success.isoformat() if s.last_success else None,
                    "failures": s.failures,
                    "last_error": s.last_error,
                    "empty_runs": s.empty_runs,
                    "ever_had_items": s.ever_had_items,
                    "known": s.known,
                }
                for name, s in state.sources.items()
            },
            "seen": {key: day.isoformat() for key, day in state.seen.items()},
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        temporary.replace(self._path)


def _source(raw: dict[str, Any]) -> SourceState:
    return SourceState(
        last_success=_date(raw.get("last_success")),
        failures=int(raw.get("failures", 0)),
        last_error=raw.get("last_error"),
        empty_runs=int(raw.get("empty_runs", 0)),
        ever_had_items=bool(raw.get("ever_had_items", False)),
        known={str(k): str(v) for k, v in raw.get("known", {}).items()},
    )


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None
