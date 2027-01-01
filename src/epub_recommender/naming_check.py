"""Lists books whose names aren't standard, with a suggested name (FR4).

The columns are those of epub-renamer's plan plus a reason. It's a reference: these files are never renamed by the app.
The renamer can apply such a plan, and it adds .epub to every new name. So a row it shouldn't act on keeps the
original name, and anything but an EPUB has a path the renamer can't find.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .common.filenames import NOT_ALLOWED, number_text, parse

COLUMNS = ("new_filename", "original_filename", "author_last", "author_first", "series", "series_number", "title",
           "path", "reason")


def check(con: sqlite3.Connection, root: Path) -> list[dict[str, str]]:
    """One row for each present copy that needs a better name, using what the scan found out about it."""
    rows = []
    for copy in con.execute("SELECT * FROM copy WHERE path IS NOT NULL AND status = 'present' ORDER BY path"):
        original = os.path.basename(copy["path"])
        name, extension = (original, "") if copy["medium"] == "audiobook" else os.path.splitext(original)
        if not (reason := _reason(name)):
            continue
        last, first = _split_author(copy["author"] or "")
        number = number_text(copy["series_number"], copy["series_last_number"]) if copy["series"] else ""
        rows.append({
            "new_filename": _suggest(copy, last, first, number, extension) or original, "original_filename": original,
            "author_last": last, "author_first": first, "series": copy["series"] or "", "series_number": number,
            "title": copy["title"], "path": str(root / copy["path"]) if copy["format"] == "epub" else copy["path"],
            "reason": reason})
    return rows


def _reason(name: str) -> str | None:
    book = parse(name)
    if book is None:
        return "The name isn't \"Last, First — Series #NN — Title\" or \"Last, First — Title\"."
    if book.author is None:
        return "The author is unknown."
    if book.series and "#" not in name:
        return "The series is in brackets after the title."
    return None


def _suggest(copy: sqlite3.Row, last: str, first: str, number: str, extension: str) -> str:
    """Empty when a guess would lose something: no full author name, or a reading-order prefix to keep."""
    if not (last and first) or copy["order_number"] is not None:
        return ""
    series = f"{copy['series']} #{number} — " if copy["series"] else ""
    return NOT_ALLOWED.sub("—", f"{last}, {first} — {series}{copy['title']}").rstrip(" .") + extension


def _split_author(author: str) -> tuple[str, str]:
    """'Last, First' or 'First Last' as (last, first)."""
    if "," in author:
        last, first = author.split(",", 1)
    else:
        first, _, last = author.strip().rpartition(" ")
    return last.strip(), first.strip()

