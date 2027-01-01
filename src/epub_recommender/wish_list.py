"""The books the reader would like to own (TRK-10). It only records them: a wished book is never a work, so it's never a pick."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from . import catalog, history, ordering, reports
from .common.authors import split_authors
from .common.normalize import author_key, title_key
from .db import DATABASE_PATH
from .errors import AppError

CSV = DATABASE_PATH.parent / "wish_list.csv"
COLUMNS = ("number", "title", "author", "series", "series_number", "already_read", "added_on")
LONGEST = 300  # of a title or a name
Item = dict[str, Any]


def items(con: sqlite3.Connection) -> list[Item]:
    """The list, in the reader's order. `name` is the title, or the place in a series if the title isn't known."""
    rows = con.execute("""SELECT l.id, l.title, l.author, l.series_id, s.name AS series, l.series_number, l.already_read, l.added_on
                          FROM wish_list l LEFT JOIN series s ON s.id = l.series_id WHERE NOT taken_off ORDER BY place, l.id""")
    found = []
    for row in rows:
        place = f"book {row['series_number']:g} of {row['series']}" if row["series"] else ""
        found.append(dict(row) | {"in_series": place, "name": row["title"] or place[0].upper() + place[1:]})
    return found


def add(con: sqlite3.Connection, title: str, author: str, already_read: bool, today: date) -> int:
    """Puts a typed book on top of the list. Returns its number."""
    title, author = " ".join(title.split()), " ".join(author.split())
    if not title:
        raise AppError("Type the title first.")
    if max(len(title), len(author)) > LONGEST:
        raise AppError(f"That's too long. Use at most {LONGEST} characters.")
    if any(item["title"] and title_key(item["title"]) == title_key(title) and author_key(item["author"]) == author_key(author)
           for item in items(con)):
        raise AppError(f"“{title}” is already on your wish list.")
    with con:
        return _insert(con, today, title=title, author=author, already_read=already_read)


def add_places(con: sqlite3.Connection, series: int, books: Sequence[tuple[int, str | None]], author: str, today: date) -> list[int]:
    """Puts books of a series on top of the list, each with its title if that's known. The first one comes first."""
    with con:
        return [_insert(con, today, title=title, author=author, series_id=series, series_number=number)
                for number, title in reversed(books)]


def name(con: sqlite3.Connection, item: int, title: str) -> None:
    """The title of a book of which only the place was known. Empty: it isn't known after all."""
    title = " ".join(title.split())
    if len(title) > LONGEST:
        raise AppError(f"That's too long. Use at most {LONGEST} characters.")
    with con:
        con.execute("UPDATE wish_list SET title = ? WHERE id = ? AND series_id IS NOT NULL", (title or None, item))


def move(con: sqlite3.Connection, item: int, place: int) -> None:
    with con:
        _arrange(con, ordering.with_moved([other["id"] for other in items(con)], item, place))


def take_off(con: sqlite3.Connection, numbers: Sequence[int]) -> None:
    with con:
        con.execute("UPDATE wish_list SET taken_off = 1 WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(numbers),))


def put_back(con: sqlite3.Connection, item: int, place: int) -> None:
    """Undo for `take_off`, in its old place."""
    order = ordering.with_moved([other["id"] for other in items(con)], item, place)
    with con:
        con.execute("UPDATE wish_list SET taken_off = 0 WHERE id = ?", (item,))
        _arrange(con, order)


def arrived(con: sqlite3.Connection) -> dict[int, int]:
    """The books on the list that are in the library now: each with its work ID. The reader decides what to do."""
    by_title: dict[str, list[tuple[int, set[str]]]] = {}
    people: dict[int, set[str]] = {}
    for work, key in con.execute("SELECT a.work_id, n.key FROM work_author a JOIN person_alias n ON n.person_id = a.person_id"):
        people.setdefault(work, set()).add(key)
    for work, key in con.execute("SELECT id, title_key FROM work WHERE id IN"
                                 " (SELECT work_id FROM copy WHERE status = 'present') ORDER BY id"):
        by_title.setdefault(key, []).append((work, people.get(work, set())))
    found = {}
    for item in items(con):
        author = author_key(item["author"])
        works = ([work for work, authors in by_title.get(title_key(item["title"]), []) if not author or author in authors]
                 if item["title"] else [])
        if not works and item["series_id"]:
            works = [work for (work,) in con.execute("""
                SELECT w.id FROM work w JOIN copy c ON c.work_id = w.id AND c.status = 'present'
                WHERE w.series_id = ? AND (w.series_number = ? OR ? BETWEEN w.series_number AND c.series_last_number) ORDER BY w.id""",
                (item["series_id"], item["series_number"], item["series_number"]))]
        if works:
            found[item["id"]] = works[0]
    return found


def in_reading(con: sqlite3.Connection) -> dict[int, int]:
    """The books on the list that the reading history has: each with its work ID."""
    done = {work for work, reading in history.readings(con).items() if reading.status in ("read", "reading")}
    find, found = catalog.finder(con), {}
    for item in items(con):
        if item["title"] and (works := find(item["title"], split_authors(item["author"])) & done):
            found[item["id"]] = min(works)
    return found


def save_csv(con: sqlite3.Connection, path: Path) -> int:
    """Returns how many books were saved."""
    rows = [{**item, "number": number, "title": item["title"] or "", "series": item["series"] or "",
             "series_number": f"{item['series_number']:g}" if item["series"] else "",
             "already_read": "yes" if item["already_read"] else "no"}
            for number, item in enumerate(items(con), 1)]
    reports.write(path, COLUMNS, [{name: row[name] for name in COLUMNS} for row in rows])
    return len(rows)


def _insert(con: sqlite3.Connection, today: date, **values: Any) -> int:
    """On top of the list."""
    con.execute("UPDATE wish_list SET place = place + 1")
    marks = ", ".join("?" * (len(values) + 2))
    number = con.execute(f"INSERT INTO wish_list (place, added_on, {', '.join(values)}) VALUES ({marks})",
                         (1, today.isoformat(), *values.values())).lastrowid
    assert number is not None
    return number


def _arrange(con: sqlite3.Connection, order: Sequence[int]) -> None:
    con.executemany("UPDATE wish_list SET place = ? WHERE id = ?", [(place, item) for place, item in enumerate(order, 1)])
