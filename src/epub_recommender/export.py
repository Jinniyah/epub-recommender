"""Saves the reader's own data as CSV files that other programs can read (TRK-3). Nothing is sent anywhere."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from . import answers, edits, elsewhere, history, wish_list
from .common.csv_files import write_csv

EVENTS = {"started": "started", "finished": "read", "didnt_finish": "life is too short"}
OUTCOMES = {"not_today": "not today", "read": "read it", "never": "life is too short"}
COLUMNS = {
    "reading_history.csv": ("title", "author", "what", "date", "stars", "reason", "came_from", "source", "saved_at"),
    "tbr.csv": ("place", "title", "author"),
    "corrections.csv": ("title", "author", "field", "yours", "default", "changed_at"),
    "why_it_didnt_fit.csv": ("title", "author", "request", "answer", "reason", "your_words", "remember", "forgotten_at", "said_at"),
}
Rows = Iterable[Mapping[str, Any]]
Books = Mapping[int, Mapping[str, str]]


def save(con: sqlite3.Connection, folder: Path) -> dict[str, int]:
    """Writes the files into this new folder. Returns how many rows each one has."""
    names = answers.authors(con)
    books = {work: {"title": title, "author": edits.in_words(names.get(work, []))}
             for work, title in con.execute("SELECT id, title FROM work")}
    found = (_history(con, books), _tbr(con, books), _corrections(con, books), _reasons(con, books))
    counts = {}
    for (name, columns), rows in zip(COLUMNS.items(), map(list, found), strict=True):
        write_csv(folder / name, columns, rows)
        counts[name] = len(rows)
    counts["wish_list.csv"] = wish_list.save_csv(con, folder / "wish_list.csv")
    return counts


def _history(con: sqlite3.Connection, books: Books) -> Rows:
    came_from = elsewhere.sources(con)
    for row in con.execute("SELECT * FROM reading_event ORDER BY id"):
        yield {**books[row["work_id"]], "what": EVENTS[row["kind"]], "date": row["date"], "stars": _plain(row["rating"]),
               "reason": row["reason"], "came_from": came_from.get(row["work_id"]),
               "source": row["source"], "saved_at": row["created_at"]}


def _tbr(con: sqlite3.Connection, books: Books) -> Rows:
    return ({"place": place, **books[work]} for place, work in enumerate(history.tbr(con), 1))


def _corrections(con: sqlite3.Connection, books: Books) -> Rows:
    for row in con.execute("SELECT * FROM correction ORDER BY changed_at, work_id, field"):
        yield {**books[row["work_id"]], "field": row["field"].replace("_", " "), "yours": _plain(json.loads(row["value"])),
               "default": _plain(json.loads(row["base"])), "changed_at": row["changed_at"]}


def _reasons(con: sqlite3.Connection, books: Books) -> Rows:
    """One row for each reason, or for an answer without any. Answers that were undone are left out."""
    for row in con.execute("""SELECT f.*, s.request, r.trait, r.wants, r.level, r.removed_at
                             FROM feedback f LEFT JOIN search s ON s.id = f.search_id
                              LEFT JOIN feedback_reason r ON r.feedback_id = f.id WHERE f.undone_at IS NULL ORDER BY f.id, r.id"""):
        reason = answers.Reason(row["trait"], row["wants"], row["level"]).label if row["trait"] else ""
        yield {**books[row["work_id"]], "request": row["request"], "answer": OUTCOMES[row["outcome"]], "reason": reason,
               "your_words": row["typed_reason"],
               "remember": "yes" if row["carry_forward"] else "no", "forgotten_at": row["removed_at"], "said_at": row["created_at"]}


def _plain(value: Any) -> Any:
    if isinstance(value, list):
        return edits.in_words(value)
    return f"{value:g}" if isinstance(value, float) else value
