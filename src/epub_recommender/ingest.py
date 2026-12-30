"""Runs the ingest steps in order, for the command line now and the web page later (ADR-001)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import catalog, details, libib, naming_check, people, scanner
from .config import Config
from .errors import AppError
from .reports import Problem


@dataclass(frozen=True)
class Result:
    books: scanner.Result
    names: list[dict[str, str]]  # rows for the naming check
    problems: list[Problem]  # from every step, each listed once
    libib: libib.Result | None  # None if there is no export, or it couldn't be used
    libib_error: str | None
    look_alikes: int  # author names waiting for an answer
    works: catalog.Result


def run(con: sqlite3.Connection, settings: Config, covers: Path, authors: Path,
        progress: Callable[[int, int], None]) -> Result:
    """A bad Libib export is only a problem to report: it doesn't undo the scan."""
    people.apply_edits(con, authors)  # first, so a problem with the list stops before anything has changed
    root = Path(settings.library.root)
    books = scanner.scan(con, settings.library, settings.sources)
    names = naming_check.check(con, root)
    problems = books.problems + details.read_all(con, books.files, covers, progress)
    shelf = error = None
    if settings.libib.export_path:
        try:
            shelf = libib.import_export(con, settings.libib)
        except AppError as bad_export:
            error = str(bad_export)
            problems.append(Problem(settings.libib.export_path, error))
    return Result(books, names, list(dict.fromkeys(problems)),  # one bad file can be found twice
                  shelf, error, people.update_list(con, authors), catalog.update_works(con))
