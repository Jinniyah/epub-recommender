"""The lists a scan leaves for the reader to act on: problems and names that aren't standard."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .common.book_files import BookFileError
from .common.csv_files import write_csv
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
        raise AppError(f"The books were scanned, but {path} is open in another program. "
                       "Close it and scan again to bring it up to date.") from None
