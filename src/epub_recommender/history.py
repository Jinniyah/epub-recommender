"""What has been read, worked out from reading events (ADR-005)."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Status = Literal["unread", "reading", "read", "didnt_finish"]


@dataclass(frozen=True)
class Reading:
    status: Status = "unread"
    times_read: int = 0
    last_read: str | None = None  # as exact as we know: '2019', '2019-05' or '2019-05-20'
    rating: float | None = None  # the newest one given


@dataclass(frozen=True)
class Event:
    id: int
    kind: str
    date: str | None
    rating: float | None


def summarize(events: Sequence[Event]) -> Reading:
    """The status of one work. A book that was ever finished stays read, even if a reread was abandoned."""
    ends = [event for event in events if event.kind != "started"]
    finished = [event for event in ends if event.kind == "finished"]
    open_start = any(event.kind == "started" and not any(_happened_after(end, event) for end in ends)
                     for event in events)
    status: Status = "unread"
    if open_start:
        status = "reading"
    elif finished:
        status = "read"
    elif ends:
        status = "didnt_finish"
    rated = [event for event in ends if event.rating is not None]
    return Reading(status, len(finished), max((e.date for e in finished if e.date), default=None),
                   max(rated, key=lambda event: event.id).rating if rated else None)


def readings(con: sqlite3.Connection) -> dict[int, Reading]:
    """Every work that has history, by work ID. Any other work is `Reading()`: unread."""
    events = defaultdict(list)
    for work, *event in con.execute("SELECT work_id, id, kind, date, rating FROM reading_event ORDER BY id"):
        events[work].append(Event(*event))
    return {work: summarize(items) for work, items in events.items()}


def undo(con: sqlite3.Connection, event: int) -> int:
    """Remove an event, or everything recorded in the same bulk action. Returns how many were removed."""
    return con.execute("""DELETE FROM reading_event WHERE id = :id
                          OR batch_id = (SELECT batch_id FROM reading_event WHERE id = :id)""", {"id": event}).rowcount


def _happened_after(end: Event, start: Event) -> bool:
    """By date as far as both are known, otherwise by which was recorded later."""
    if end.date and start.date:
        exact = min(len(end.date), len(start.date))
        if end.date[:exact] != start.date[:exact]:
            return end.date > start.date
    return end.id > start.id
