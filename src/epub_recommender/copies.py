"""Writes copies. The one rule kept here: a manual correction is never overwritten."""
from __future__ import annotations

import sqlite3
from typing import Any

# Each source column covers its own field and these others.
COVERED = {"title": (), "author": (), "series": ("series_number", "series_last_number"), "version": ("version_kind",),
           "blurb": (), "narrator": ()}


def insert(con: sqlite3.Connection, values: dict[str, Any]) -> None:
    con.execute(f"INSERT INTO copy ({', '.join(values)}) VALUES ({_marks(values)})", tuple(values.values()))


def update(con: sqlite3.Connection, row: sqlite3.Row, values: dict[str, Any]) -> bool:
    """Save what differs from `row`. False if nothing did. Column names come from our code, never from a file."""
    manual = {name for field, others in COVERED.items() if row[f"{field}_source"] == "manual"
              for name in (field, f"{field}_source", *others)}
    changes = {name: value for name, value in values.items() if name not in manual and row[name] != value}
    if changes:
        con.execute(f"UPDATE copy SET ({', '.join(changes)}) = ({_marks(changes)}) WHERE id = ?",
                    (*changes.values(), row["id"]))
    return bool(changes)


def _marks(values: dict[str, Any]) -> str:
    return ", ".join("?" * len(values))
