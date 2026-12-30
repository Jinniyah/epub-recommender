"""The lists a scan leaves for the reader to act on, and reading back the ones they can edit."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .common.book_files import BookFileError
from .common.csv_files import read_csv, write_csv
from .errors import AppError


@dataclass(frozen=True)
class Problem:
    path: str  # inside the library root
    message: str


def unreadable(path: str, error: Exception) -> Problem:
    reason = str(error) if isinstance(error, BookFileError) else "The file can't be opened"
    return Problem(path, f"{reason}. Replace it, or check that it opens.")


def write(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> None:
    """Replace a report. It lists what is wrong now, so it's empty when all is well."""
    try:
        write_csv(path, columns, rows)
    except PermissionError:
        raise AppError(f"{path} is open in another program, so it couldn't be updated. "
                       "Everything else is saved. Close it and run this again.") from None


def yes_or_no(answer: str, question: str) -> bool | None:
    """None if it isn't answered yet. `question` says which answer to correct."""
    answers = {"": None, "yes": True, "y": True, "no": False, "n": False}
    if (word := answer.strip().lower()) not in answers:
        raise AppError(f"The answer for {question} must be yes or no, not \"{answer}\".")
    return answers[word]


def read_edited(path: Path, columns: Sequence[str]) -> list[dict[str, str]]:
    """Read a list the reader edited in Excel. It must be closed there, because the scan writes it again afterwards."""
    try:
        path.open("r+b").close()
        try:
            rows = read_csv(path)
        except UnicodeDecodeError:  # Excel's plain "CSV" type
            rows = read_csv(path, encoding="cp1252")
    except PermissionError:
        raise AppError(f"{path} is open in another program. Close it, then scan again.") from None
    except UnicodeDecodeError:
        raise AppError(f"{path} can't be read. In Excel, save it as \"CSV UTF-8\".") from None
    if rows and not rows[0].keys() >= set(columns):
        raise AppError(f"{path} is missing a column. Undo that change, or delete the file and scan to get a new one.")
    return rows
