"""What has been read, worked out from reading events (ADR-005)."""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from . import ordering
from .errors import AppError

Status = Literal["unread", "reading", "read", "didnt_finish"]
LOVED = 5  # stars
CHOICES = {"unread": "Not read", "tbr": "TBR", "reading": "In progress", "read": "Read", "loved": "Read, loved it",
           "didnt_finish": "Life is too short"}
EVENTS = {"reading": "started", "read": "finished", "loved": "finished", "didnt_finish": "didnt_finish"}  # what a choice records
COLUMNS = ("id", "work_id", "kind", "date", "rating", "reason", "source", "batch_id", "created_at")  # of reading_event


@dataclass(frozen=True)
class Reading:
    status: Status = "unread"
    times_read: int = 0
    last_read: str | None = None  # as exact as we know: '2019', '2019-05' or '2019-05-20'
    rating: float | None = None  # the newest one given
    unwanted: bool = False  # the reader said "Life is too short" without ever starting it

    @property
    def begun(self) -> bool:
        """Whether this book begins its series. Turning one down doesn't."""
        return self.status != "unread" and not self.unwanted


@dataclass(frozen=True)
class Event:
    id: int
    kind: str
    date: str | None
    rating: float | None
    source: str = "manual"


def about(day: str) -> date:
    """A day to count with, in the middle of the month or year if that's all we know."""
    return date.fromisoformat(day + {4: "-07-01", 7: "-15"}.get(len(day), ""))


def summarize(events: Sequence[Event]) -> Reading:
    """The status of one work. A book that was ever finished stays read, even if a reread was abandoned."""
    ends = [event for event in events if event.kind != "started"]
    finished = [event for event in ends if event.kind == "finished"]
    status: Status = "unread"
    if _open_starts(events):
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


def choice_of(reading: Reading, listed: bool = False) -> str:
    """`listed`: it's on the TBR list."""
    if listed:
        return "tbr"
    return "loved" if reading.status == "read" and reading.rating == LOVED else reading.status


def tbr(con: sqlite3.Connection) -> list[int]:
    """The TBR list, in the reader's order. A book that was started or read keeps its place unseen, in case that is undone."""
    done = {work for work, reading in readings(con).items() if reading.status != "unread"}
    return [work for work in ordering.listed(con, ordering.TBR) if work not in done]


def change(con: sqlite3.Connection, work: int, choice: str, today: date, search: int | None = None) -> int:
    """The reader picks one of CHOICES for a book. Returns the change, to undo it. `search` is where the book was picked.

    A book that was read before stays read when a reread is stopped.
    """
    now = readings(con).get(work, Reading())
    if choice not in CHOICES:
        raise AppError("Choose one of the reading statuses.")
    listed = tbr(con)
    place = listed.index(work) + 1 if work in listed else 0
    if choice == choice_of(now, bool(place)):
        raise AppError(f"That book is already marked as “{CHOICES[choice]}”.")
    if choice == "tbr" and now.times_read:
        raise AppError("You've read that book before. The TBR list is for books you haven't read yet.")
    if choice == "tbr" and con.execute("SELECT 1 FROM copy WHERE work_id = ? AND status = 'present'", (work,)).fetchone() is None:
        raise AppError("The app can't find that book in your library. Only books you own can be on the TBR list.")
    before = _events(con, work)
    with con:
        ordering.forget(con, ordering.TBR, work)
        if choice == "tbr":
            con.execute("DELETE FROM reading_event WHERE work_id = ?", (work,))
            ordering.move(con, ordering.TBR, tbr(con), work, 1)
        elif choice == "unread" and now.status == "reading":
            _delete(con, _open_starts([Event(**{name: row[name] for name in Event.__annotations__}) for row in before]))
        elif choice == "unread":
            con.execute("DELETE FROM reading_event WHERE work_id = ?", (work,))
        elif now.status == "read" and choice == "loved":
            con.execute("UPDATE reading_event SET rating = ? WHERE id = ?", (LOVED, last_finish(con, work)["id"]))
        elif now.status == "read" and choice == "read":
            con.execute("UPDATE reading_event SET rating = NULL WHERE work_id = ? AND rating = ?", (work, LOVED))
        else:
            if now.status == "read" and choice == "didnt_finish":  # it wasn't read after all
                con.execute("DELETE FROM reading_event WHERE work_id = ? AND kind = 'finished'", (work,))
            con.execute("INSERT INTO reading_event (work_id, kind, date, rating, source) VALUES (?, ?, ?, ?, 'manual')",
                        (work, EVENTS[choice], today.isoformat(), LOVED if choice == "loved" else None))
            if choice == "reading":
                ordering.forget(con, ordering.READING, work)
        return _log(con, EVENTS.get(choice, choice), work, before, place, search)


def in_progress(con: sqlite3.Connection) -> dict[int, str | None]:
    """The books being read, in the reader's order, each with the date it was started. A newly started one comes first."""
    now = {work for work, reading in readings(con).items() if reading.status == "reading"}
    started = {row["work_id"]: row["date"] for row in con.execute(
        "SELECT work_id, date, max(id) AS newest FROM reading_event WHERE kind = 'started' GROUP BY work_id ORDER BY newest DESC")
        if row["work_id"] in now}
    return {work: started[work] for work in ordering.arranged(con, ordering.READING, list(started))}


def last_finish(con: sqlite3.Connection, work: int) -> sqlite3.Row | None:
    """The newest time a book was read: its event, date and rating."""
    return con.execute("SELECT id, work_id, date, rating FROM reading_event WHERE work_id = ? AND kind = 'finished' ORDER BY id DESC",
                       (work,)).fetchone()


def ended(con: sqlite3.Connection, kind: Literal["finished", "didnt_finish"]) -> dict[int, list[sqlite3.Row]]:
    """Every time each book was read, or was given up on: the event, its date and rating, the newest one last."""
    found = defaultdict(list)
    for row in con.execute("SELECT id, work_id, date, rating FROM reading_event WHERE kind = ? ORDER BY id", (kind,)):
        found[row["work_id"]].append(row)
    return found


def rate(con: sqlite3.Connection, event: int, rating: float, since: int = 0) -> int:
    """Returns the change, to undo it. If it follows right on the change `since`, undoing takes back both."""
    return _edit(con, event, "rating", rating, since)


def set_date(con: sqlite3.Connection, event: int, day: str, today: date, since: int = 0) -> int:
    """When a book was finished, as '2001-02-03', '2001-02' or '2001'. Empty: the reader doesn't remember.

    Returns the change, as `rate` does.
    """
    known = read_day(day, today)
    _check_start(con, event, known)
    return _edit(con, event, "date", known, since)


def finish(con: sqlite3.Connection, work: int, day: str, rating: float | None, today: date) -> int:
    """Records one time that a book was read, maybe long ago. `day` is as in `set_date`. Returns the change, to undo it."""
    known, listed, before = read_day(day, today), tbr(con), _events(con, work)
    with con:
        ordering.forget(con, ordering.TBR, work)
        event = con.execute("INSERT INTO reading_event (work_id, kind, date, rating, source) VALUES (?, 'finished', ?, ?, 'manual')",
                            (work, known, rating)).lastrowid
        _check_start(con, event, known)
        return _log(con, "finished", work, before, listed.index(work) + 1 if work in listed else 0)


def _check_start(con: sqlite3.Connection, event: int | None, known: str | None) -> None:
    """A book can't be finished before the day it was started."""
    if known:
        begun = con.execute("""SELECT max(date) FROM reading_event s WHERE kind = 'started' AND id < ?1
                                 AND substr(date, 1, length(?2)) > ?2
                                 AND work_id = (SELECT work_id FROM reading_event WHERE id = ?1)
                                 AND NOT EXISTS (SELECT 1 FROM reading_event WHERE work_id = s.work_id AND kind <> 'started'
                                                                               AND id > s.id AND id < ?1)""", (event, known)).fetchone()[0]
        if begun:  # with that date, the book would count as still being read
            raise AppError(f"You started it on {begun}, so it can't be finished before that.")


def read_day(day: str, today: date) -> str | None:
    """A date as typed on a page, as exact as the reader knows it, or None if it's empty.

    Also as Americans write it, with the month first, such as '2/3/2001' or '2/2001'.
    """
    day = day.strip()
    if not day:
        return None
    if american := re.fullmatch(r"([0-9]{1,2})/(?:([0-9]{1,2})/)?([0-9]{4})", day):
        month, number, year = american.groups()
        day = "-".join([year, month.zfill(2)] + ([number.zfill(2)] if number else []))
    try:
        if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}){0,2}", day):
            raise ValueError
        about(day)
    except ValueError:
        raise AppError(f"That isn't a date. Type a day, such as {today} or {american_day(today)}, a month, such as {today:%Y-%m},"
                       " or only the year.") from None
    if day > today.isoformat()[:len(day)]:
        raise AppError("That date hasn't come yet.")
    return day


def american_day(day: date) -> str:
    return f"{day.month}/{day.day}/{day.year}"


def _edit(con: sqlite3.Connection, event: int, column: str, value: object, since: int) -> int:
    """`column` is always one of the fixed names above."""
    row = con.execute("SELECT work_id FROM reading_event WHERE id = ? AND kind = 'finished'", (event,)).fetchone()
    if row is None:
        raise AppError("That was already undone.")
    before = _events(con, row["work_id"])
    with con:
        con.execute(f"UPDATE reading_event SET {column} = ? WHERE id = ?", (value, event))
        first = _saved_change(con, since) if since else None
        together = first and first["work_id"] == row["work_id"] and first["after"] == before
        return _log(con, column, row["work_id"], *((first["before"], first.get("place", 0)) if together else (before, 0)))


def mark_read(con: sqlite3.Connection, works: Sequence[int], day: str, today: date) -> tuple[int, int]:
    """Marks all of these books as read, without a rating, or none of them if something is wrong. `day` is as in `set_date`.

    A book that has history by now is left as it is. Returns the change, to undo it, and how many books it marked.
    """
    known, now = read_day(day, today), readings(con)
    owned = {work for (work,) in con.execute("SELECT work_id FROM copy WHERE status = 'present'")}
    if not works:
        raise AppError("Tick at least one book first.")
    if not owned.issuperset(works):
        raise AppError("One of those books isn't in your library any more. Refresh the page and try again.")
    marked = [work for work in dict.fromkeys(works) if now.get(work, Reading()).status == "unread"]
    if not marked:
        raise AppError("Those books are all marked already. Refresh the page to see them.")
    with con:
        number = con.execute("INSERT INTO event_log (kind) VALUES ('marked')").lastrowid
        assert number is not None
        changes = []
        for work in marked:
            listed = tbr(con)
            place = listed.index(work) + 1 if work in listed else 0
            ordering.forget(con, ordering.TBR, work)
            con.execute("INSERT INTO reading_event (work_id, kind, date, source, batch_id) VALUES (?, 'finished', ?, 'manual', ?)",
                        (work, known, f"marked {number}"))
            changes.append(_log(con, "finished", work, [], place))
        con.execute("UPDATE event_log SET detail = ? WHERE id = ?", (json.dumps({"changes": changes}), number))
    return number, len(marked)


def take_back_many(con: sqlite3.Connection, number: int) -> list[int]:
    """Undoes `mark_read`. Returns the books that were changed again since, which are left alone."""
    row = con.execute("SELECT detail ->> 'changes' FROM event_log WHERE id = ? AND kind = 'marked'", (number,)).fetchone()
    if row is None:
        raise AppError("There's nothing to undo there.")
    changes, kept = json.loads(row[0]), []
    with con:
        for change_ in reversed(changes):  # so each book finds the TBR list as it was when it left
            saved = _saved_change(con, change_)
            if _changed_since(con, saved):
                kept.append(saved["work_id"])
            else:
                _put_back(con, saved)
        if len(kept) == len(changes):
            raise AppError("That can't be undone any more, because the books were changed again.")
    return kept[::-1]


def take_back(con: sqlite3.Connection, number: int) -> None:
    """Puts a book's history and its place on the TBR list back as before a change. Refused if it changed again since."""
    saved = _saved_change(con, number)
    if _changed_since(con, saved):
        raise AppError("That can't be undone any more, because the book was changed again.")
    with con:
        _put_back(con, saved)


def _changed_since(con: sqlite3.Connection, saved: dict[str, Any]) -> bool:
    work = saved["work_id"]
    return _events(con, work) != saved["after"] or (work in tbr(con)) != saved.get("listed", False)


def _put_back(con: sqlite3.Connection, saved: dict[str, Any]) -> None:
    work = saved["work_id"]
    ordering.forget(con, ordering.TBR, work)
    con.execute("DELETE FROM reading_event WHERE work_id = ?", (work,))
    for event in saved["before"]:
        con.execute(f"INSERT INTO reading_event ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                    [event[name] for name in COLUMNS])
    if saved.get("place"):
        ordering.move(con, ordering.TBR, tbr(con), work, saved["place"])
    con.execute("INSERT INTO event_log (kind, work_id) VALUES ('undo', ?)", (work,))


def _events(con: sqlite3.Connection, work: int) -> list[dict[str, Any]]:
    return [dict(row) for row in con.execute(f"SELECT {', '.join(COLUMNS)} FROM reading_event WHERE work_id = ? ORDER BY id", (work,))]


def _log(con: sqlite3.Connection, kind: str, work: int, before: list[dict[str, Any]], place: int, search: int | None = None) -> int:
    """Every change keeps the book's whole history from before and after it, so an undo restores exactly that.

    `place` is where it was on the TBR list, 0 if it wasn't.
    """
    detail = json.dumps({"before": before, "after": _events(con, work), "place": place, "listed": work in tbr(con)})
    number = con.execute("INSERT INTO event_log (kind, search_id, work_id, detail) VALUES (?, ?, ?, ?)",
                         (kind, search, work, detail)).lastrowid
    assert number is not None
    return number


def _saved_change(con: sqlite3.Connection, number: int) -> dict[str, Any]:
    row = con.execute("SELECT work_id, detail FROM event_log WHERE id = ? AND detail ->> 'after' IS NOT NULL", (number,)).fetchone()
    if row is None:
        raise AppError("There's nothing to undo there.")
    return json.loads(row["detail"]) | {"work_id": row["work_id"]}


def _delete(con: sqlite3.Connection, events: Sequence[Event]) -> None:
    con.executemany("DELETE FROM reading_event WHERE id = ?", [(event.id,) for event in events])


def _open_starts(events: Sequence[Event]) -> list[Event]:
    """Every start that the book wasn't put down after."""
    ends = [event for event in events if event.kind != "started"]
    return [event for event in events if event.kind == "started" and not any(_happened_after(end, event) for end in ends)]


def _happened_after(end: Event, start: Event) -> bool:
    """By date as far as both are known, otherwise by which was recorded later."""
    if end.date and start.date:
        exact = min(len(end.date), len(start.date))
        if end.date[:exact] != start.date[:exact]:
            return end.date > start.date
    return end.id > start.id
