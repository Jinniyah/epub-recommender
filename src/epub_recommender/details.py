"""Reads what is inside each book, once for every version of its files: blurb, cover, audiobook details (FR3).

Work is saved in batches, so an interrupted run carries on where it stopped.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .common.audio_files import read_audiobook
from .common.book_files import BookFileError, read_book
from .common.images import thumbnail
from .common.sanitize import safe_html
from .db import DATABASE_PATH
from .scanner import EXTENSIONS, TEMPORARY, Problem, unreadable

COVERS = DATABASE_PATH.parent / "covers"
BATCH = 100
MAX_BLURB = 20_000


@dataclass(frozen=True)
class Details:
    blurb: str | None = None
    cover: bytes | None = None  # a finished thumbnail
    narrator: str | None = None
    chapters: int | None = None
    minutes: int | None = None


def cover_path(covers: Path, copy: int) -> Path:
    return covers / f"{copy}.jpg"


def read_all(con: sqlite3.Connection, root: Path, covers: Path,
             progress: Callable[[int, int], None] = lambda done, total: None) -> list[Problem]:
    """Read every new or changed book. One that can't be read is a problem, and is tried again next time."""
    copies = con.execute("SELECT * FROM copy WHERE status = 'present' AND file_stamp IS NOT details_stamp ORDER BY path").fetchall()
    covers.mkdir(parents=True, exist_ok=True)
    problems = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0, len(copies), BATCH):
            batch = copies[start:start + BATCH]
            results = list(pool.map(lambda copy: _read(root, copy), batch))
            with con:
                for copy, result in zip(batch, results, strict=True):
                    if isinstance(result, Problem):
                        problems.append(result)
                    else:
                        _save(con, covers, copy, result)
            progress(start + len(batch), len(copies))
    return problems


def _read(root: Path, copy: sqlite3.Row) -> Details | Problem:
    path = root / copy["path"]
    try:
        return _read_audio(path, copy["author"]) if copy["medium"] == "audiobook" else _read_ebook(path)
    except (BookFileError, OSError) as error:
        return unreadable(copy["path"], error)


def _read_audio(path: Path, author: str | None) -> Details:
    files = [path] if path.is_file() else sorted(
        file for file in path.rglob("*")
        if file.suffix.lower() in EXTENSIONS["audiobook"] and not file.name.startswith(TEMPORARY))
    if not files:
        raise BookFileError("The audio files are gone")
    info = read_audiobook(files, author)
    return Details(None, thumbnail(info.cover) if info.cover else None, info.narrator, len(files), info.minutes)


def _read_ebook(path: Path) -> Details:
    info = read_book(path)
    blurb = safe_html((info.description or "")[:MAX_BLURB]).strip()
    return Details(blurb or None, thumbnail(info.cover) if info.cover else None)


def _save(con: sqlite3.Connection, covers: Path, copy: sqlite3.Row, details: Details) -> None:
    file = cover_path(covers, copy["id"])
    if details.cover:
        file.write_bytes(details.cover)
    else:
        file.unlink(missing_ok=True)  # the earlier version of the book had one
    con.execute("UPDATE copy SET blurb = ?, blurb_source = ?, chapters = ?, minutes = ?, details_stamp = ? WHERE id = ?",
                (details.blurb, "file" if details.blurb else None, details.chapters, details.minutes,
                 copy["file_stamp"], copy["id"]))
    if copy["narrator_source"] != "manual":
        con.execute("UPDATE copy SET narrator = ?, narrator_source = ? WHERE id = ?",
                    (details.narrator, "file" if details.narrator else None, copy["id"]))
