"""Shows a book's file in its folder (UI-5). The reader reads on another device, so nothing is ever opened (ADR-008)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .common import show_file
from .common.paths import resolve_inside
from .config import Config
from .errors import AppError

PAPER = "Check your physical library."


def digital_copies(con: sqlite3.Connection, work: int) -> list[sqlite3.Row]:
    return con.execute("""SELECT id, medium, format, version_kind, collection, path FROM copy
                          WHERE work_id = ? AND status = 'present' AND path IS NOT NULL ORDER BY medium DESC, id""", (work,)).fetchall()


def show(con: sqlite3.Connection, copy: int, settings: Config) -> None:
    """Only a copy that the app knows, inside one of the source folders in the settings."""
    row = con.execute("SELECT c.path, w.title FROM copy c JOIN work w ON w.id = c.work_id WHERE c.id = ? AND c.path IS NOT NULL",
                      (copy,)).fetchone()
    if row is None:
        raise AppError("The app has no file for that copy.")
    root = Path(settings.library.root)
    if not root.is_dir():
        raise AppError(f"Your book drive isn't connected: the app can't find {root}. Connect it, then try again. Picks, Look "
                       "up and your lists still work.")
    try:
        file = resolve_inside(root / row["path"], [root / source.path for source in settings.sources])
    except ValueError:
        raise AppError("That file isn't in one of your library folders.") from None
    if not file.exists():
        raise AppError(f"“{row['title']}” isn't in its folder any more. It may have been moved or renamed. To find it again, "
                       "press Exit and run run.bat scan.")
    try:
        show_file.select(file)
    except OSError:
        raise AppError(f"Windows couldn't show the file. It's in {file.parent}.") from None
