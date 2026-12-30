"""Imports a Libib export: every row as it is, and a copy for each physical book (FR6, FR7).

The rows also hold hints for cataloging, such as series, "Found in: ..." and the reading status.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import copies
from .common.authors import SUFFIX, last_first
from .common.csv_files import read_csv
from .common.sanitize import safe_html
from .config import Libib
from .errors import AppError

COLLECTION = "Physical books"
NEEDED = {"id", "title", "creators", "first_name", "last_name", "description", "group", "tags", "notes", "added"}
NUMBER = r"\d{1,3}(?:\.\d+)?"
# "Series 01", "Series Book 3", "Series #2.5", "Series Books 1-3". Not "part 1 of 3".
POSITION = re.compile(rf"\D*(?P<first>{NUMBER})(?:\s*(?:-|–|&|and)\s*(?P<last>{NUMBER}))?")


@dataclass
class Result:
    rows: int = 0
    present: int = 0  # physical books
    withdrawn: int = 0
    missing: int = 0  # were in an earlier export


def import_export(con: sqlite3.Connection, settings: Libib) -> Result:
    """Bring the rows and the physical copies up to date with the export. Safe to repeat."""
    if unsupported := [tag for tag, wanted in settings.include_tags.items() if wanted and tag != "physical"]:
        raise AppError(f"[libib.include_tags]: only physical books can be included for now. "
                       f"Set these to false: {', '.join(unsupported)}.")
    rows = _read(Path(settings.export_path))
    known = {row["libib_id"]: row for row in con.execute("SELECT * FROM copy WHERE libib_id IS NOT NULL")}
    result = Result(rows=len(rows))
    with con:
        for row in rows:
            data = json.dumps({name: value for name, value in row.items() if value}, ensure_ascii=False)
            con.execute("INSERT INTO libib_row (libib_id, data) VALUES (?, ?) ON CONFLICT (libib_id) DO UPDATE SET "
                        "data = excluded.data, imported_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')", (row["id"], data))
            values = _physical_copy(row, settings)
            if values is None:
                continue
            if copy := known.pop(row["id"], None):
                copies.update(con, copy, values)
            else:
                copies.insert(con, values)
            if values["status"] == "withdrawn":
                result.withdrawn += 1
            else:
                result.present += 1
        for copy in known.values():
            if copy["status"] == "present":
                copies.update(con, copy, {"status": "missing"})
                result.missing += 1
    return result


def position(notes: str) -> tuple[float | None, float | None]:
    """The series number at the end of the first line, and the last one of a range. Anything unclear is unknown."""
    line = notes.partition("\n")[0].strip()
    match = POSITION.fullmatch(line)
    if not match or "found in" in line.lower():  # that is the number of another book
        return None, None
    first, last = float(match["first"]), float(match["last"]) if match["last"] else None
    return (first, last) if last is None or last > first else (None, None)


def _read(path: Path) -> list[dict[str, str]]:
    try:
        rows = read_csv(path)
    except (OSError, UnicodeDecodeError):
        raise AppError(f"The Libib export {path} can't be read. Check export_path in your settings.") from None
    if not rows or not rows[0].keys() >= NEEDED or not all(row["id"].strip() for row in rows):
        raise AppError(f"{path} isn't a complete Libib export. Export your library from Libib again as CSV.")
    if len({row["id"].strip() for row in rows}) < len(rows):
        raise AppError(f"{path} lists the same book ID twice. Export your library from Libib again as CSV.")
    return [{name: value.strip() for name, value in row.items()} for row in rows]


def _authors(creators: str, last_name: str) -> list[str]:
    """Everyone in 'Ann B. Doe, Bo Roe' as 'Last, First'. Libib's own first name leaves out middle names."""
    people: list[str] = []
    for part in (part.strip() for part in re.split(r"[,;]|\s&\s|\sand\s", creators)):
        if people and SUFFIX.fullmatch(part):
            people[-1] += f" {part}"  # "Ann Doe, Jr."
        elif part:
            people.append(part)
    authors = [last_first(person) for person in people]
    if people and last_name and people[0].lower().endswith(f" {last_name.lower()}") and not SUFFIX.fullmatch(last_name):
        authors[0] = f"{last_name}, {people[0][:-len(last_name)].strip()}"  # knows that "Le Guin" is one last name
    return authors


def _physical_copy(row: dict[str, str], settings: Libib) -> dict[str, Any] | None:
    tags = {tag.strip().lower() for tag in row["tags"].split(",")}
    formats = [tag for tag in settings.physical_format_tags if tag.lower() in tags]
    if not formats or not settings.include_tags.get("physical"):
        return None
    form, _, stated = formats[0].partition(" - ")  # "paperback - new" is a format and a condition
    conditions = [tag for tag in settings.condition_tags if tag.lower() in tags]
    condition = max(conditions, key=len, default=stated or None)  # "used - like new" says more than "used"
    author = "; ".join(_authors(row["creators"], row["last_name"]))
    blurb = safe_html(row["description"])
    number, last_number = position(row["notes"]) if row["group"] else (None, None)
    return {
        "medium": "physical", "format": form, "condition": condition, "collection": COLLECTION, "libib_id": row["id"],
        "status": "withdrawn" if tags & {tag.lower() for tag in settings.skip_tags} else "present",
        "signed": int("signed" in tags), "added_on": row["added"] or None,
        "title": row["title"], "title_source": "libib",
        "author": author or None, "author_source": "libib" if author else None,
        "series": row["group"] or None, "series_number": number, "series_last_number": last_number,
        "series_source": "libib" if row["group"] else None,
        "blurb": blurb or None, "blurb_source": "libib" if blurb else None,
    }
