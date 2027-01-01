"""Saves the reader's corrections as a CSV that Libib can import (TRK-8). The app never changes anything in Libib itself."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

from . import corrections, libib, reports
from .common.csv_files import FORMULA
from .errors import AppError
from .names import natural

FILE = "libib_changes.csv"  # beside the database
# Only what the app corrects, and the codes by which Libib knows a book. A column that isn't in the file can't be overwritten.
COLUMNS = ("item_type", "ean_isbn13", "upc_isbn10", "title", "creators", "group", "notes")
FIELDS = (*corrections.NAMED, *corrections.PLACED)


class Entry(NamedTuple):
    title: str
    rows: list[dict[str, str]]  # one for each edition in Libib. Empty: this book is left out
    why_not: str


def entries(con: sqlite3.Connection) -> dict[int, Entry]:
    """Every book with a corrected title, author, series or number, by title."""
    changed: dict[int, dict[str, Any]] = {}
    titles = {}
    for work, title, field, value in con.execute("""
            SELECT c.work_id, w.title, c.field, c.value FROM correction c JOIN work w ON w.id = c.work_id
            WHERE c.value <> c.was ORDER BY w.title COLLATE NOCASE, w.id"""):
        if field in FIELDS:
            changed.setdefault(work, {})[field] = json.loads(value)
            titles[work] = title
    return {work: Entry(titles[work], *_rows(con, work, facts)) for work, facts in changed.items()}


def _rows(con: sqlite3.Connection, work: int, facts: Mapping[str, Any]) -> tuple[list[dict[str, str]], str]:
    # A row that the last import didn't have is a book that was removed from Libib. One import takes a few seconds
    rows = [json.loads(data) for (data,) in con.execute("""
        SELECT data FROM libib_row WHERE work_id = ?
        AND imported_at >= (SELECT strftime('%Y-%m-%dT%H:%M:%SZ', max(imported_at), '-1 minute') FROM libib_row)
        ORDER BY libib_id""", (work,))]
    if not rows:
        return [], "it isn't in Libib"
    known = [row for row in rows if row.get("ean_isbn13") or row.get("upc_isbn10")]
    if not known:
        return [], "it has no ISBN or barcode in Libib"
    place = con.execute("SELECT s.name, w.series_number FROM work w LEFT JOIN series s ON s.id = w.series_id WHERE w.id = ?",
                        (work,)).fetchone()
    new = [(row, _corrected(row, facts, *place)) for row in known]
    different = [after for before, after in new if any(before.get(name, "") != after[name] for name in COLUMNS)]
    if not different:
        return [], "Libib already has it"
    # write_csv puts an apostrophe before such a text to make it safe in a spreadsheet, and Libib would take that over
    safe = [row for row in different if not any(FORMULA.match(value) for value in row.values())]
    return safe, "" if safe else "its title, author, series or notes start with a character that a spreadsheet could run as a formula"


def _corrected(row: Mapping[str, str], facts: Mapping[str, Any], series: str | None, number: float | None) -> dict[str, str]:
    new = {name: row.get(name, "") for name in COLUMNS}
    if "title" in facts:
        new["title"] = facts["title"]
    if "authors" in facts:
        new["creators"] = ", ".join(map(natural, facts["authors"]))
    if "series" in facts or "number" in facts:
        new["group"] = series or ""
        if "series" in facts or libib.position(new["notes"]) != (number, None):
            new["notes"] = _notes(new["notes"], row.get("group", ""), series, number)
    return new


def _notes(notes: str, old_series: str, series: str | None, number: float | None) -> str:
    """The place in the series is the first line of the notes. Everything else in them stays."""
    first, _, rest = notes.partition("\n")
    about_series = libib.position(notes) != (None, None) or first.strip() and first.strip().casefold() == old_series.casefold()
    place = f"{series} {number:g}" if series and number is not None else ""
    return "\n".join(filter(None, [place, rest if about_series else notes]))


def save(con: sqlite3.Connection, path: Path, only_first: bool = False) -> list[str]:
    """Returns the titles of the books in the file."""
    books = [entry for entry in entries(con).values() if entry.rows][:1 if only_first else None]
    if not books:
        raise AppError("None of your changes can go to Libib, so no file was saved.")
    reports.write(path, COLUMNS, [row for book in books for row in book.rows])
    return [book.title for book in books]
