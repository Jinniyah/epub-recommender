"""What has been read, worked out from reading events (ADR-005)."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from .errors import AppError

Status = Literal["unread", "reading", "read", "didnt_finish"]


@dataclass(frozen=True)
class Reading:
    status: Status = "unread"
    times_read: int = 0
    last_read: str | None = None  # as exact as we know: '2019', '2019-05' or '2019-05-20'
    rating: float | None = None  # the newest one given
    unwanted: bool = False  # the reader said "Life is too short" without ever starting it


@dataclass(frozen=True)
class Event:
    id: int
    kind: str
    date: str | None
    rating: float | None
    source: str = "manual"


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
                   max(rated, key=lambda event: event.id).rating if rated else None,
                   status == "didnt_finish" and all(event.kind != "started" and event.source == "manual" for event in events))


def readings(con: sqlite3.Connection) -> dict[int, Reading]:
    """Every work that has history, by work ID. Any other work is `Reading()`: unread."""
    events = defaultdict(list)
    for work, *event in con.execute("SELECT work_id, id, kind, date, rating, source FROM reading_event ORDER BY id"):
        events[work].append(Event(*event))
    return {work: summarize(items) for work, items in events.items()}


def start(con: sqlite3.Connection, work: int, today: date, search: int | None = None) -> int:
    """The reader starts a book today. Returns the event. `search` is where it was picked, if it was."""
    if readings(con).get(work, Reading()).status == "reading":
        raise AppError("You're already reading that book.")
    return _record(con, work, "started", today, search)


def finish(con: sqlite3.Connection, work: int, today: date, search: int | None = None) -> int:
    """The reader marks a book as read, today unless they change the date. Returns the event."""
    if con.execute("SELECT 1 FROM reading_event WHERE work_id = ? AND kind = 'finished' AND date = ?",
                   (work, today.isoformat())).fetchone():
        raise AppError("That book is already marked as read today.")
    return _record(con, work, "finished", today, search)


def give_up(con: sqlite3.Connection, work: int, today: date, search: int | None = None) -> int:
    """"Life is too short": no search shows the book again, whether it was started or not. Returns the event."""
    if readings(con).get(work, Reading()).status == "didnt_finish":
        raise AppError("You already said that about this book.")
    return _record(con, work, "didnt_finish", today, search)


def begun(con: sqlite3.Connection, loved: Collection[int] = ()) -> set[int]:
    """Books that count as read or started for their series. `loved` books were read.

    An unwanted book is only passed over in a series that was begun with another book. If it's all there is of a series,
    the reader never began it, and the rest stays away: nobody starts with book 2.
    """
    all_readings, series = readings(con), dict(con.execute("SELECT id, series_id FROM work").fetchall())
    read = {work for work, reading in all_readings.items() if reading.status != "unread" and not reading.unwanted} | set(loved)
    known = {series[work] for work in read if series[work] is not None}
    return read | {work for work, reading in all_readings.items() if reading.unwanted and series[work] in known}


def _record(con: sqlite3.Connection, work: int, kind: str, today: date, search: int | None) -> int:
    with con:
        event = con.execute("INSERT INTO reading_event (work_id, kind, date, source) VALUES (?, ?, ?, 'manual')",
                            (work, kind, today.isoformat())).lastrowid
        con.execute("INSERT INTO event_log (kind, search_id, work_id) VALUES (?, ?, ?)", (kind, search, work))
    return event


def rate(con: sqlite3.Connection, event: int, rating: float) -> None:
    _change(con, event, "rating", rating)


def set_date(con: sqlite3.Connection, event: int, day: str, today: date) -> None:
    """When a book was finished, as '2001-02-03'. Empty: the reader doesn't remember."""
    if day:
        try:
            known = date.fromisoformat(day)
        except ValueError:
            raise AppError("That isn't a date.") from None
        if known > today:
            raise AppError("That date hasn't come yet.")
        day = known.isoformat()
        begun = con.execute("""SELECT max(date) FROM reading_event s WHERE kind = 'started' AND id < ?1 AND date > ?2
                                 AND work_id = (SELECT work_id FROM reading_event WHERE id = ?1)
                                 AND NOT EXISTS (SELECT 1 FROM reading_event WHERE work_id = s.work_id AND kind <> 'started'
                                                                               AND id > s.id AND id < ?1)""", (event, day)).fetchone()[0]
        if begun:  # with that date, the book would count as still being read
            raise AppError(f"You started it on {begun}, so it can't be finished before that.")
    _change(con, event, "date", day or None)


def _change(con: sqlite3.Connection, event: int, column: str, value: object) -> None:
    """`column` is always one of the fixed names above. Only what the reader finished themselves, not what came from Libib."""
    with con:
        if not con.execute(f"UPDATE reading_event SET {column} = ? WHERE id = ? AND kind = 'finished' AND source = 'manual'",
                           (value, event)).rowcount:
            raise AppError("That was already undone.")


def take_back(con: sqlite3.Connection, event: int) -> None:
    """Undo a start or a finish, with its date and rating."""
    with con:
        if not con.execute("INSERT INTO event_log (kind, work_id) SELECT 'undo', work_id FROM reading_event"
                           " WHERE id = ? AND source = 'manual'", (event,)).rowcount:
            raise AppError("That was already undone.")
        undo(con, event)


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
