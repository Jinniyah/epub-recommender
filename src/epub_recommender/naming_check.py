"""Lists books whose names aren't standard, with a suggested name (FR4).

The columns are those of epub-renamer's plan plus a reason. It's a reference: the app never renames anything.
The renamer can apply such a plan, and it adds .epub to every new name. So a row it shouldn't act on keeps the
original name, and anything but an EPUB has a path the renamer can't find.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from .common.filenames import parse

COLUMNS = ("new_filename", "original_filename", "author_last", "author_first", "series", "series_number", "title",
           "path", "reason")
NOT_ALLOWED = re.compile(r'[\\/:*?"<>|]')  # in a Windows file name


def check(con: sqlite3.Connection, root: Path) -> list[dict[str, str]]:
    """One row for each present copy that needs a better name, using what the scan found out about it."""
    rows = []
    for copy in con.execute("SELECT * FROM copy WHERE path IS NOT NULL AND status = 'present' ORDER BY path"):
        original = os.path.basename(copy["path"])
        name, extension = (original, "") if copy["medium"] == "audiobook" else os.path.splitext(original)
        if not (reason := _reason(name)):
            continue
        last, first = _split_author(copy["author"] or "")
        number = _number(copy["series_number"], copy["series_last_number"]) if copy["series"] else ""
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


def _number(first: float | None, last: float | None) -> str:
    if first is None:
        return "ZZ"  # position unknown, never a guess at 01
    return "-".join(f"{whole:02d}" + (f"{part:g}"[1:] if part else "")
                    for whole, part in ((int(n), round(n % 1, 4)) for n in (first, last) if n is not None))
