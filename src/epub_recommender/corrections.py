"""The reader's own corrections of a book's details and ratings (UI-12). They win over every other source.

A scan works out what the files and Libib say, keeps that as the default, and then puts the corrections on top.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from typing import Any

COLUMNS = ("field", "value", "was", "base", "base_source", "changed_at")
NAMED = ("title", "authors")  # with one of these corrected, a book is also found by the corrected name
PLACED = ("series", "number")


def by_work(con: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """The corrected values of every book that has any."""
    found: dict[int, dict[str, Any]] = defaultdict(dict)
    for work, field, value in con.execute("SELECT work_id, field, value FROM correction"):
        found[work][field] = json.loads(value)
    return found


def of(con: sqlite3.Connection, work: int) -> dict[str, dict[str, Any]]:
    """The corrections of one book by field, with everything known about each."""
    return {row["field"]: {name: json.loads(row[name]) if name in ("value", "was", "base") else row[name] for name in COLUMNS}
            for row in con.execute(f"SELECT {', '.join(COLUMNS)} FROM correction WHERE work_id = ? ORDER BY field", (work,))}


def replace(con: sqlite3.Connection, work: int, rows: dict[str, dict[str, Any]]) -> None:
    con.execute("DELETE FROM correction WHERE work_id = ?", (work,))
    con.executemany("INSERT INTO correction (work_id, field, value, was, base, base_source, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [(work, field, *(json.dumps(row[name], ensure_ascii=False) for name in ("value", "was", "base")),
                      row["base_source"], row["changed_at"])
                     for field, row in rows.items()])


def keep_default(con: sqlite3.Connection, work: int, field: str, value: Any, source: str | None) -> None:
    """What this field would be without the correction."""
    con.execute("UPDATE correction SET base = ?1, base_source = ?2 WHERE work_id = ?3 AND field = ?4"
                " AND (base <> ?1 OR base_source IS NOT ?2)",
                (json.dumps(value, ensure_ascii=False), source, work, field))


def apart(con: sqlite3.Connection) -> dict[int, set[int]]:
    """For each book, the ones with the same name that the reader keeps apart from it."""
    found: dict[int, set[int]] = defaultdict(set)
    for one, other in con.execute("SELECT one_id, other_id FROM different_book"):
        found[one].add(other)
        found[other].add(one)
    return found
