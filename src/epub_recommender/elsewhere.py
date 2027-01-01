"""Books read elsewhere, such as from a library (TRK-9): works without copies, so they can't be a pick or count as owned.

They count for a series, and once the AI described one, its rating teaches the app like any other.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import date
from typing import Any, NamedTuple

from . import catalog, edits, history, names, series
from .common.authors import split_authors
from .errors import AppError

FIELDS = ("title", "author", "series", "number", "series_id", "came_from", "status", "date", "rating")  # of the form, all as text
PARENTS = "(SELECT parent_id FROM series WHERE parent_id > 0)"
# Authors that the series of ?1 has only because of that book
ONLY_HERE = f"""series_id = (SELECT series_id FROM work WHERE id = ?1) AND series_id NOT IN {PARENTS}
                AND person_id NOT IN (SELECT a.person_id FROM work_author a JOIN work w ON w.id = a.work_id
                                      WHERE w.id <> ?1 AND w.series_id = (SELECT series_id FROM work WHERE id = ?1))"""
# Everything that is known about the book ?1, in an order in which it can be put back. Its author and series are only
# there if the app knows them from this book alone
KEPT = {
    "person": f"""id IN (SELECT person_id FROM work_author WHERE work_id = ?1)
                  AND id NOT IN (SELECT person_id FROM work_author WHERE work_id <> ?1)
                  AND id NOT IN (SELECT person_id FROM series_person WHERE ({ONLY_HERE}) IS NOT TRUE)""",
    "series": f"""id = (SELECT series_id FROM work WHERE id = ?1) AND id NOT IN {PARENTS}
                  AND id NOT IN (SELECT series_id FROM work WHERE id <> ?1 AND series_id > 0)
                  AND id NOT IN (SELECT series_id FROM wish_list WHERE series_id > 0)""",
    "series_person": ONLY_HERE,
    "work": "id = ?1",
    **dict.fromkeys(("work_author", "read_elsewhere", "reading_event", "profile", "correction", "list_item", "feedback",
                     "work_description", "number_suggestion"), "work_id = ?1"),
    "different_book": "?1 IN (one_id, other_id)",
}
PARTS = {"person": "person_alias", "series": "series_alias", "feedback": "feedback_reason"}
Rows = list[dict[str, Any]]


class Added(NamedTuple):
    work: int
    change: int = 0  # to undo it. 0: nothing is saved yet, because this book is in the library
    owned: bool = False


def add(con: sqlite3.Connection, typed: Mapping[str, str], today: date, owned: int = 0) -> Added:
    """Puts a book in the reading history that the reader doesn't own. `owned` is a book of the library that they said it is."""
    title, author, series_name, came_from = (" ".join(typed[name].split()) for name in ("title", "author", "series", "came_from"))
    for name, text in (("title", title), ("author", author), ("series", series_name), ("place it came from", came_from)):
        if len(text) > edits.LONGEST["title"]:
            raise AppError(f"That {name} is too long. Use at most {edits.LONGEST['title']} characters.")
    people = [edits.known_name(con, name) for name in split_authors(author)]
    if not title or not people:
        raise AppError("Type the title and the author, so the app knows the book if you ever buy it.")
    number = edits.read_number(typed["number"])
    if number is not None and not series_name:
        raise AppError("Type the name of the series too, or leave its number empty.")
    if typed["status"] not in ("read", "reading"):
        raise AppError("Choose whether you've read it or are reading it now.")
    history.read_day(typed["date"], today)  # nothing is saved if the date is wrong

    found = catalog.finder(con)(title, people)
    present = {work for (work,) in con.execute("SELECT work_id FROM copy WHERE status = 'present'")}
    work = min(found & present or found, default=0)
    now = history.readings(con).get(work, history.Reading()).status
    if now == "read" or now == typed["status"]:
        raise AppError(f"“{_title(con, work)}” is already marked as {'read' if now == 'read' else 'in progress'}"
                       f"{' and is in your library' if work in present else ''}. You can change that on its own page.")
    if work in present:
        if owned != work:
            return Added(work, owned=True)
        return Added(work, _record(con, work, typed, today), owned=True)
    new = "book" if not work else "" if about(con, work) else "row"  # what goes away with Undo
    with con:
        if new == "book":
            work = catalog.add_work(con, title, "manual", people)
            if typed["series_id"].isdecimal() and int(typed["series_id"][:18]) in names.find_series(con, series_name):
                con.execute("UPDATE work SET series_id = ? WHERE id = ?", (int(typed["series_id"][:18]), work))
    change = _record(con, work, typed, today)  # refused if it ends before it began, and then nothing else may change
    with con:
        was = _rows(con, "SELECT * FROM read_elsewhere WHERE work_id = ?1", work)
        con.execute("INSERT OR REPLACE INTO read_elsewhere (work_id, came_from, series, series_number) VALUES (?, ?, ?, ?)",
                    (work, came_from, series_name or None, number))
        con.execute("UPDATE event_log SET detail = json_set(detail, '$.new', ?, '$.was', json(?)) WHERE id = ?",
                    (new, json.dumps(was), change))
    series.place_works(con)
    return Added(work, change)


def _record(con: sqlite3.Connection, work: int, typed: Mapping[str, str], today: date) -> int:
    if typed["status"] == "reading":
        return history.change(con, work, "reading", today)
    return history.finish(con, work, typed["date"], int(typed["rating"]) if typed["rating"] else None, today)


def take_back(con: sqlite3.Connection, change: int) -> None:
    """Undo for `add`. Refused if the book was changed since."""
    row = con.execute("SELECT work_id, detail ->> 'new' AS new, detail ->> 'was' AS was FROM event_log WHERE id = ?", (change,)).fetchone()
    history.take_back(con, change)
    with con:
        if row["new"]:
            con.execute("DELETE FROM read_elsewhere WHERE work_id = ?", (row["work_id"],))
        if row["new"] == "book" and not _in_library(con, row["work_id"]):
            _delete(con, row["work_id"])
        for values in json.loads(row["was"] or "[]"):
            con.execute("DELETE FROM read_elsewhere WHERE work_id = ?", (row["work_id"],))
            edits.insert(con, "read_elsewhere", values)
    if row["was"] and row["new"] != "book":
        edits.work_out(con, row["work_id"])  # the series it had before


def about(con: sqlite3.Connection, work: int) -> dict[str, Any] | None:
    """Where the book came from, and whether it can be removed again. None for a book that wasn't read elsewhere."""
    row = con.execute("SELECT came_from FROM read_elsewhere WHERE work_id = ?", (work,)).fetchone()
    return {"came_from": row["came_from"], "removable": not _in_library(con, work)} if row else None


def sources(con: sqlite3.Connection) -> dict[int, str]:
    """Where each of these books came from, as far as the reader said so."""
    return dict(con.execute("SELECT work_id, came_from FROM read_elsewhere WHERE came_from <> ''").fetchall())


def remove(con: sqlite3.Connection, work: int) -> int:
    """Forgets a book that was added by mistake, with its history. Returns the change, to undo it. An owned one is refused."""
    if not (known := about(con, work)) or not known["removable"]:
        raise AppError("Only a book that you added yourself, and never had in your library, can be removed.")
    with con:
        kept = _delete(con, work)
        number = con.execute("INSERT INTO event_log (kind, detail) VALUES ('removed', ?)", (json.dumps(kept),)).lastrowid
    assert number is not None
    return number


def put_back(con: sqlite3.Connection, number: int) -> None:
    """Undo for `remove`."""
    row = con.execute("SELECT detail FROM event_log WHERE id = ? AND kind = 'removed'", (number,)).fetchone()
    if row is None:
        raise AppError("There's nothing to undo there.")
    kept = json.loads(row["detail"])
    try:
        with con:
            for table, rows in kept["rows"].items():
                for values in rows:
                    edits.insert(con, table, values)
            work = kept["rows"]["work"][0]["id"]
            con.executemany("UPDATE event_log SET work_id = ? WHERE id = ?", [(work, event) for event in kept["events"]])
            con.executemany("UPDATE series SET entry_work_id = ? WHERE id = ?", [(work, start) for start in kept["starts"]])
            con.execute("DELETE FROM event_log WHERE id = ?", (number,))
    except sqlite3.IntegrityError:
        raise AppError("That can't be undone any more, because the author or the series was changed since.") from None


def _in_library(con: sqlite3.Connection, work: int) -> bool:
    """Now or before, as a file or in Libib."""
    return con.execute("SELECT 1 FROM copy WHERE work_id = ?1 UNION SELECT 1 FROM libib_row WHERE work_id = ?1",
                       (work,)).fetchone() is not None


def _delete(con: sqlite3.Connection, work: int) -> dict[str, Any]:
    """Returns all that is needed to put it back."""
    rows: dict[str, Rows] = {}
    for table, which in KEPT.items():
        rows[table] = _rows(con, f"SELECT * FROM {table} WHERE {which}", work)
        if other := PARTS.get(table):
            rows[other] = [found for row in rows[table] for found in _rows(con, f"SELECT * FROM {other} WHERE {table}_id = ?1", row["id"])]
    kept = {"rows": rows, "events": [row["id"] for row in _rows(con, "SELECT id FROM event_log WHERE work_id = ?1", work)],
            "starts": [row["id"] for row in _rows(con, "SELECT id FROM series WHERE entry_work_id = ?1", work)]}
    for table in ("reading_event", "feedback"):  # with these, a book can't be deleted
        con.execute(f"DELETE FROM {table} WHERE work_id = ?", (work,))
    con.executemany("DELETE FROM series_person WHERE series_id = :series_id AND person_id = :person_id", rows["series_person"])
    con.execute("DELETE FROM work WHERE id = ?", (work,))
    for table in ("series", "person"):
        con.executemany(f"DELETE FROM {table} WHERE id = ?", [(row["id"],) for row in rows[table]])
    return kept


def _rows(con: sqlite3.Connection, query: str, value: int) -> Rows:
    return [dict(row) for row in con.execute(query, (value,))]


def _title(con: sqlite3.Connection, work: int) -> str:
    return con.execute("SELECT title FROM work WHERE id = ?", (work,)).fetchone()[0]
