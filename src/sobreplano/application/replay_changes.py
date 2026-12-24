"""Runs the change detector over the stored history, as if it had existed all along (SPEC 17b)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sobreplano.domain.catalog_history import ProjectHistory
from sobreplano.domain.changes import Change, ProjectState, detect_changes, state_of
from sobreplano.domain.listings import publication_cutoff


@dataclass(frozen=True)
class Replay:
    """What the detector would have written: the days compared, and the changes of all of them."""

    days: dict[str, list[date]]  # by developer, the days with a succeeded run
    changes: list[Change]


def replay_changes(
    histories: Sequence[ProjectHistory], run_days: Mapping[str, Sequence[date]]
) -> Replay:
    """Take a photo after each developer's succeeded run and compare it with the one before.

    A day whose run failed takes no photo, so the next good one is compared with the last.
    """
    changes: list[Change] = []
    days = {slug: sorted(set(runs)) for slug, runs in run_days.items()}
    for slug, runs in days.items():
        projects = [h for h in histories if h.listing.developer_slug == slug]
        price_days = {day for history in projects for day in history.price_days}
        before: dict[UUID, ProjectState] = {}
        for day in runs:
            price_cutoff = publication_cutoff(d for d in price_days if d <= day)
            run_cutoff = publication_cutoff(d for d in runs if d <= day)
            now = [
                state_of(history.on(day, price_cutoff, run_cutoff), day)
                for history in projects
                if min({history.created_on, *history.price_days}) <= day
            ]
            detection = detect_changes(before, now)
            changes += detection.changes
            before = {state.project_id: state for state in detection.photo}
    changes.sort(key=lambda c: (c.day, c.developer_slug, c.project, c.kind, c.unit or ""))
    return Replay(days, changes)
