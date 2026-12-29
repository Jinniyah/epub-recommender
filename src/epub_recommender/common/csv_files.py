"""CSV files that Excel opens correctly and safely (NFR9)."""
from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

# Excel runs a cell that starts like this as a formula. A leading ' makes it plain text.
FORMULA = re.compile(r"'*[=+\-@\t\r]")


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:  # the BOM tells Excel it's UTF-8
        writer = csv.DictWriter(file, columns, restval="")
        writer.writeheader()
        writer.writerows({name: _escape(value) for name, value in row.items()} for row in rows)


def read_csv(path: Path, encoding: str = "utf-8-sig") -> list[dict[str, str]]:
    """Read a CSV with a header row, undoing the escaping of `write_csv`. Missing cells are ''."""
    with path.open(encoding=encoding, newline="") as file:
        return [{name: _unescape(value) for name, value in row.items() if name is not None}
                for row in csv.DictReader(file, restval="")]


def _escape(value: Any) -> Any:
    return "'" + value if isinstance(value, str) and FORMULA.match(value) else value


def _unescape(value: str) -> str:
    return value[1:] if value.startswith("'") and FORMULA.match(value) else value
