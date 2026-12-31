"""Shows a book's file in its folder (UI-5). The reader reads on another device, so nothing is ever opened (ADR-008)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .common import show_file
from .config import Config
from .errors import AppError

PAPER = "Check your physical library."


def digital_copies(con: sqlite3.Connection, work: int) -> list[sqlite3.Row]:
    return con.execute("""SELECT id, medium, format, version_kind, collection, path FROM copy
                          WHERE work_id = ? AND status = 'present' AND path IS NOT NULL ORDER BY medium DESC, id""", (work,)).fetchall()


def show(con: sqlite3.Connection, copy: int, settings: Config) -> None:
    """Only a copy that the app knows, inside one of the source folders in the settings."""
    row = con.execute("SELECT path FROM copy WHERE id = ? AND path IS NOT NULL", (copy,)).fetchone()
    if row is None:
        raise AppError("The app has no file for that copy.")
    root = Path(settings.library.root)
    if not root.is_dir():
        raise AppError(f"The library folder {root} can't be found. Connect the drive, then try again.")
    file = (root / row["path"]).resolve()  # follows links and "..", so the check below is about the real place
    if not any(file.is_relative_to(folder) and file != folder
               for folder in ((root / source.path).resolve() for source in settings.sources)):
        raise AppError("That file isn't in one of your library folders.")
    if not file.exists():
        raise AppError("That file isn't in its folder any more. The next scan of your library will find out where it went.")
    try:
        show_file.select(file)
    except OSError:
        raise AppError(f"Windows couldn't show the file. It's in {file.parent}.") from None
