"""What every page needs: the library, the settings, and the data that came with a change."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from flask import abort, current_app, g, request

from . import db
from .common.llm import Answer
from .config import Config
from .errors import AppError

AskAI = Callable[[str, str, Mapping[str, Any]], Answer]  # the instructions, the question, and the form of the answer


@dataclass(frozen=True)
class Tools:
    """Set once, when the app starts."""
    settings: Config
    database: Path
    ask_ai: AskAI
    covers: Path
    wish_csv: Path


def tools() -> Tools:
    return current_app.extensions["tools"]


def library() -> sqlite3.Connection:
    """One connection for each request: SQLite connections can't be shared between threads."""
    if "library" not in g:
        g.library = db.connect(tools().database)
    return g.library


def close_library(_error: BaseException | None) -> None:
    if con := g.pop("library", None):
        con.close()


def saved(number: int, table: str = "search") -> int:
    """The ID, if there is such a row. `table` is always a fixed name."""
    # A larger number than SQLite can hold would be an error, instead of a row that isn't there
    if number >= 2**63 or library().execute(f"SELECT 1 FROM {table} WHERE id = ?", (number,)).fetchone() is None:
        abort(404)
    return number


def title_of(work: int) -> str:
    return library().execute("SELECT title FROM work WHERE id = ?", (work,)).fetchone()[0]


def sent_data(**defaults: Any) -> dict[str, Any]:
    """The data that came with a change. Each value must be of the same type as its default."""
    data = request.get_json(silent=True)
    values = {name: data.get(name, default) for name, default in defaults.items()} if isinstance(data, dict) else None
    if values is None or any(type(value) is not type(defaults[name]) for name, value in values.items()):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    return values
