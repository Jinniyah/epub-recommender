"""Puts an earlier backup in the place of the database, without losing the one there is now (TRK-3, ADR-009).

Nothing here touches a book. The database changes in one step at the very end, so stopping halfway leaves it as it was.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from . import db, renames, spending
from .errors import AppError

IN_USE = ("The app or a scan is using the database. Press Exit in the app, or wait until the scan is done, then try again. "
          "Nothing was changed.")


class Damaged(Exception):
    """The present database itself can't be read."""


class Backup(NamedTuple):
    path: Path
    made: datetime
    inside: str  # in words


class Restored(NamedTuple):
    before: Path | None  # the database as it was. None if there was none
    damaged: bool  # that one
    forgotten: int  # renames since the backup that the list of old names doesn't know any more


def backups(database: Path) -> list[Backup]:
    """Every copy in the backup folder, also those with a name of their own, newest first."""
    found = [Backup(path, datetime.fromtimestamp(path.stat().st_mtime), _inside(path))
             for path in (database.parent / "backups").glob("*.db")]
    return sorted(found, key=lambda backup: (backup.made, backup.path.name), reverse=True)


def _inside(path: Path) -> str:
    try:
        # As one that never changes, so looking at a backup doesn't put other files beside it
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?immutable=1", uri=True)) as con:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'copy'").fetchone():
                return "empty"
            books = con.execute("SELECT count(*) FROM work").fetchone()[0]
            known = con.execute("SELECT count(DISTINCT work_id) FROM reading_event").fetchone()[0]
    except sqlite3.OperationalError:
        return "from before the app kept a reading history"
    except sqlite3.DatabaseError:
        return "damaged"
    return f"{books:,} books, {known:,} with reading history"


def restore(database: Path, backup: Path) -> Restored:
    """If it can't be done, this raises an error and the database stays as it was."""
    new = database.with_name(f"{database.stem}-restoring.tmp")
    _remove(new)
    try:
        _ready(backup, new)
        before = database.parent / "backups" / f"{database.stem}-before-restore-{datetime.now():%Y%m%d-%H%M%S}.db"
        if not database.exists():
            os.replace(new, database)
            return Restored(None, False, 0)
        try:
            damaged, forgotten = False, _keep(database, before, new)
        except sqlite3.OperationalError as error:
            if error.sqlite_errorname.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
                raise AppError(IN_USE) from None
            raise
        except Damaged:
            damaged, forgotten = True, 0
            _keep_damaged(database, before)
        try:
            if damaged:  # these belong to the old database. Of a healthy one, they are already gone
                for end in ("-wal", "-shm"):
                    Path(f"{database}{end}").unlink(missing_ok=True)
            os.replace(new, database)
        except PermissionError:
            raise AppError(IN_USE) from None
        return Restored(before, damaged, forgotten)
    finally:
        _remove(new)


def _ready(backup: Path, new: Path) -> None:
    """A checked copy of the backup, brought up to date for this version of the app."""
    shutil.copyfile(backup, new)
    try:
        with closing(sqlite3.connect(new)) as con:
            healthy = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            filled = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'copy'").fetchone()
    except sqlite3.DatabaseError:
        healthy = filled = False
    if not healthy or not filled:
        raise AppError(f"That backup is {'empty' if healthy else 'damaged'}, so it can't be used. Nothing was changed. Choose another one.")
    db.migrate(new)


def _keep(database: Path, before: Path, new: Path) -> int:
    """Save the database as it is now, and tell the new one what the AI cost and which files were renamed since."""
    before.parent.mkdir(exist_ok=True)
    unfinished = before.with_suffix(".tmp")  # so half a copy never looks like a backup
    try:
        with closing(sqlite3.connect(database)) as con:
            con.row_factory = sqlite3.Row
            try:
                con.execute("PRAGMA busy_timeout = 1000")
                # Fails if another program has it open. It also puts everything into the one file, and removes those beside it
                con.execute("PRAGMA journal_mode = DELETE")
                with closing(sqlite3.connect(unfinished)) as copy:
                    con.backup(copy)
                    if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise Damaged
            except sqlite3.OperationalError:  # in use, or the disk is full
                raise
            except sqlite3.DatabaseError:
                raise Damaged from None
            with closing(db.connect(new)) as restored:
                spending.carry_over(con, restored)
                forgotten = renames.carry_over(con, restored)
        unfinished.replace(before)
        return forgotten
    finally:
        _remove(unfinished)


def _keep_damaged(database: Path, before: Path) -> None:
    """As it is, with the files beside it: another program may still save something from it."""
    for end in ("", "-wal", "-shm"):
        if (part := Path(f"{database}{end}")).exists():
            shutil.copy2(part, f"{before}{end}")


def _remove(path: Path) -> None:
    """A database that this module made, with the files beside it."""
    for end in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{end}").unlink(missing_ok=True)
