"""Runs the ingest steps in order, for the command line now and the web page later (ADR-001)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import catalog, details, libib, lookup, matches, naming_check, people, scanner, series, series_numbers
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
    match_questions: int  # titles that may be the same book, waiting for an answer
    series_questions: int
    number_questions: int  # books with a suggested number


def run(con: sqlite3.Connection, settings: Config, covers: Path, lists: Path,
        progress: Callable[[int, int], None]) -> Result:
    """`lists` is the folder with the lists the reader can edit. A bad Libib export is only a problem to report:
    it doesn't undo the scan."""
    # Answers first, so a problem with a list stops before anything has been scanned
    matches.apply_edits(con, lists / matches.FILE)
    series_numbers.apply_edits(con, lists / series_numbers.FILE)
    for editable in (series, people):
        editable.apply_edits(con, lists / editable.FILE)
        editable.update_list(con, lists / editable.FILE)  # if the scan fails, the same edits must not be read twice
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
    if unknown := len(lookup.with_pairing(con, "unknown")):
        problems.append(Problem("Book profiles", f"{unknown} books have an unknown romance pairing. "
                                                 "To list them, run: run.bat lookup romance-pairing unknown"))
    look_alikes = people.update_list(con, lists / people.FILE)
    works = catalog.update_works(con)
    series.place_works(con)
    questions = matches.update_list(con, lists / matches.FILE, works.unsure)
    return Result(books, names, list(dict.fromkeys(problems)),  # one bad file can be found twice
                  shelf, error, look_alikes, works, questions,
                  series.update_list(con, lists / series.FILE), series_numbers.update_list(con, lists / series_numbers.FILE))
