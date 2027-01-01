"""Finds the books in the library folders and keeps the `copy` table in step with them (ADR-002).

A scan only reads the library. A book is a file, or a folder of audio files. Every name is parsed on every
scan, so parser fixes reach old copies; a file is only opened when it's new or changed and its name isn't enough.
"""
from __future__ import annotations

import os
import re
import sqlite3
import stat
import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from . import copies
from .common.book_files import BookFileError, read_book
from .common.filenames import BookName, parse
from .config import Library, Source
from .errors import AppError
from .reports import Problem, unreadable

EXTENSIONS = {"ebook": {".epub", ".azw", ".azw3", ".mobi"}, "audiobook": {".mp3", ".m4a", ".m4b"}}
TEMPORARY = ("~", ".")  # how unfinished and hidden files start
VERSION = re.compile(r"[\[(](dramatized|abridged)\b[^\])]*[\])]", re.IGNORECASE)  # "[Dramatized Adaptation]"
SETTLE_SECONDS = 300  # a file newer than this may still be being written


@dataclass
class Result:
    added: int = 0
    changed: int = 0
    moved: int = 0
    missing: int = 0
    unfinished: int = 0  # too new to read yet; the next scan picks them up
    problems: list[Problem] = field(default_factory=list)
    files: dict[str, list[Path]] = field(default_factory=dict)  # the files of each book found, by its copy's path


@dataclass(frozen=True)
class _Found:
    path: str
    source: Source
    name: str  # without the extension
    format: str
    stamp: str
    files: list[Path]


class _Walk:
    """What is on disk. Paths in `unknown` couldn't be checked, so nothing there may be called missing."""

    def __init__(self, library: Library, sources: tuple[Source, ...], now: float) -> None:
        self.root = Path(library.root)
        self.exclude = {_key(folder) for folder in library.exclude}
        self.skip_extensions = {extension.lower() for extension in library.skip_extensions}
        self.other_sources = {_key(source.path) for source in sources}  # a source inside another is scanned by itself
        self.now = now
        self.found: list[_Found] = []
        self.unknown: list[str] = []
        self.unfinished = 0
        self.problems: list[Problem] = []

    def source(self, source: Source) -> None:
        if _key(source.path) not in self.exclude:
            self._folder(source, os.path.normpath(source.path), top=True)

    def _folder(self, source: Source, folder: str, top: bool = False) -> None:
        for entry in self._entries(folder):
            path = os.path.join(folder, entry.name)
            if entry.is_dir():
                if self._skip_folder(source, path, entry.name):
                    continue
                if source.layout == "folder_per_book":
                    self._book_folder(source, path, entry.name)
                else:
                    self._folder(source, path)
            elif self._is_book_file(source, path, entry.name):
                if source.layout == "folder_per_book":
                    self.problems.append(Problem(path, "This audio file isn't in a book folder. Give it its own folder."))
                else:
                    stem, extension = os.path.splitext(entry.name)
                    self._add(source, path, stem, extension, [entry])

    def _book_folder(self, source: Source, folder: str, name: str) -> None:
        """One book: every audio file in the folder and the folders inside it, such as one per disc."""
        failures = len(self.unknown)
        files = list(self._files_below(source, folder))
        if len(self.unknown) > failures:
            self.unknown.append(folder)
        elif files:
            extension = Counter(os.path.splitext(file.name)[1] for file in files).most_common(1)[0][0]
            self._add(source, folder, name, extension, files)
        else:
            self.problems.append(Problem(folder, "This book folder has no audio files in it."))

    def _files_below(self, source: Source, folder: str) -> Iterator[os.DirEntry[str]]:
        for entry in self._entries(folder):
            path = os.path.join(folder, entry.name)
            if not entry.is_dir():
                if self._is_book_file(source, path, entry.name):
                    yield entry
            elif not self._skip_folder(source, path, entry.name):
                yield from self._files_below(source, path)

    def _entries(self, folder: str) -> list[os.DirEntry[str]]:
        """What is in a folder, without links: they can lead outside the library or round in circles."""
        try:
            with os.scandir(self.root / folder) as entries:
                return sorted((entry for entry in entries if not _is_link(entry)), key=lambda entry: entry.name)
        except OSError:
            self.unknown.append(folder)
            self.problems.append(Problem(folder, "This folder can't be opened, so its books were left as they were."))
            return []

    def _skip_folder(self, source: Source, path: str, name: str) -> bool:
        return (name.lower() in {folder.lower() for folder in source.skip_dirs} or name.startswith(TEMPORARY)
                or _key(path) in self.exclude or _key(path) in self.other_sources
                or self._marked_corrupted(source, path, name))

    def _is_book_file(self, source: Source, path: str, name: str) -> bool:
        extension = os.path.splitext(name)[1].lower()
        if name.startswith(TEMPORARY) or extension in self.skip_extensions or extension not in EXTENSIONS[source.type]:
            return False
        return not self._marked_corrupted(source, path, name)

    def _marked_corrupted(self, source: Source, path: str, name: str) -> bool:
        """A file or folder whose name matches skip_name_patterns. It stays in the report until it's replaced."""
        marked = any(fnmatch(name, pattern) for pattern in source.skip_name_patterns)
        if marked:
            self.problems.append(Problem(path, "This is marked as corrupted. Replace it."))
        return marked

    def _add(self, source: Source, path: str, name: str, extension: str,
             files: list[os.DirEntry[str]]) -> None:
        stats = [file.stat() for file in files]
        # On Windows st_ctime is when the file was created here. A copied file keeps its old st_mtime.
        # File times can be slightly ahead of the clock, so a time just after `now` counts as new too.
        if any(abs(self.now - max(file.st_mtime, file.st_ctime)) < SETTLE_SECONDS for file in stats):
            self.unfinished += 1
            self.unknown.append(path)
            return
        stamp = f"{len(files)}-{sum(file.st_size for file in stats)}-{max(file.st_mtime_ns for file in stats)}"
        self.found.append(_Found(path, source, name, extension.lower().lstrip("."), stamp,
                                 sorted(Path(file.path) for file in files)))


def scan(con: sqlite3.Connection, library: Library, sources: tuple[Source, ...], now: float | None = None) -> Result:
    """Bring the copies up to date with the enabled sources. Copies of disabled sources aren't touched."""
    if not Path(library.root).is_dir():
        raise AppError(f"The library folder {library.root} can't be found. Connect the drive or correct the settings.")
    walk = _Walk(library, sources, time.time() if now is None else now)
    enabled = [source for source in sources if source.enabled]
    for source in enabled:
        walk.source(source)

    rows = {_key(row["path"]): row for row in con.execute("SELECT * FROM copy WHERE path IS NOT NULL")}
    found = {_key(book.path): book for book in walk.found}
    scanned = [source.path for source in enabled]
    configured = [source.path for source in sources]  # a copy outside these is from a folder renamed or removed since
    gone = {key: row for key, row in rows.items() if key not in found
            and (_inside(key, scanned) or not _inside(key, configured)) and not _inside(key, walk.unknown)}
    matches = {key: rows.get(key) for key in found} | _moves(found, rows, gone)

    result = Result(unfinished=walk.unfinished, problems=walk.problems,
                    files={book.path: book.files for book in walk.found})
    details = {key: _details(walk.root, book, matches[key], result.problems) for key, book in found.items()}
    with con:
        for key, book in found.items():
            _save(con, book, matches[key], details[key], result)
        kept = {row["id"] for row in matches.values() if row}
        for row in gone.values():
            if row["id"] not in kept and row["status"] == "present":
                con.execute("UPDATE copy SET status = 'missing' WHERE id = ?", (row["id"],))
                result.missing += 1
    result.problems.sort(key=lambda problem: problem.path.lower())
    return result


def _moves(found: dict[str, _Found], rows: dict[str, sqlite3.Row],
           gone: dict[str, sqlite3.Row]) -> dict[str, sqlite3.Row]:
    """New paths that are a renamed or moved copy: one gone copy and one new file have the same stamp."""
    new = Counter(book.stamp for key, book in found.items() if key not in rows)
    old = Counter(row["file_stamp"] for row in gone.values())
    by_stamp = {row["file_stamp"]: row for row in gone.values()}
    return {key: by_stamp[book.stamp] for key, book in found.items()
            if key not in rows and new[book.stamp] == 1 and old[book.stamp] == 1
            and by_stamp[book.stamp]["medium"] == book.source.type}


def from_name(name: BookName, source: str) -> dict[str, Any]:
    """What a copy with a standard name says about itself."""
    return {"title": name.title, "title_source": source, "author": name.author, "author_source": source if name.author else None,
            "series": name.series, "series_number": name.number, "series_last_number": name.last_number,
            "series_source": source if name.series else None, "order_code": name.order_code, "order_number": name.order_number}


def _details(root: Path, book: _Found, row: sqlite3.Row | None, problems: list[Problem]) -> dict[str, Any]:
    """Title, author and series, from the name if it's a standard one and otherwise from inside the file."""
    name_source = "folder" if book.source.layout == "folder_per_book" else "filename"
    if name := parse(book.name):
        return from_name(name, name_source)
    if row and row["file_stamp"] == book.stamp and row["title_source"] == "file":
        return {}  # read before, and the file hasn't changed
    title = author = series = number = None
    if name_source == "filename":
        try:
            info = read_book(root / book.path)
            title, author = info.title, next(iter(info.authors), None)
            series, number = info.series, _position(info.number)
        except (BookFileError, OSError) as error:
            problems.append(unreadable(book.path, error))
    return {"title": title or book.name, "title_source": "file" if title else name_source,
            "author": author, "author_source": "file" if author else None,
            "series": series, "series_number": number if series else None, "series_last_number": None,
            "series_source": "file" if series else None,
            "order_code": None, "order_number": None}


def _position(text: str | None) -> float | None:
    """A series number from inside a file, or None if it isn't a sensible one."""
    try:
        number = float(text or "")
    except ValueError:
        return None
    return number if 0 <= number < 10_000 else None


def _save(con: sqlite3.Connection, book: _Found, row: sqlite3.Row | None, details: dict[str, Any],
          result: Result) -> None:
    version, version_source = "original", None
    if book.source.role == "cleaned":  # the folder says so, never the file name
        version, version_source = "cleaned", "folder"
    elif marked := VERSION.search(book.name):
        version, version_source = marked[1].lower(), "folder" if book.source.layout == "folder_per_book" else "filename"
    values = {"path": book.path, "medium": book.source.type, "format": book.format, "file_stamp": book.stamp,
              "collection": book.source.collection, "source_label": book.source.label, "version_kind": version,
              "version_source": version_source, **details}
    if row is None:
        copies.insert(con, values | {"added_on": date.today().isoformat()})
        result.added += 1
        return
    if row["status"] == "missing":
        values["status"] = "present"
    if not copies.update(con, row, values):
        return
    if _key(row["path"]) != _key(book.path):
        result.moved += 1
    else:
        result.changed += 1


def _is_link(entry: os.DirEntry[str]) -> bool:
    junction = entry.stat(follow_symlinks=False).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    return entry.is_symlink() or junction


def _key(path: str) -> str:
    """Windows ignores case in paths."""
    return os.path.normpath(path).lower()


def _inside(key: str, folders: list[str]) -> bool:
    return any(key == _key(folder) or key.startswith(_key(folder) + os.sep) for folder in folders)
