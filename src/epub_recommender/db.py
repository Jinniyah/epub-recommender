"""The local SQLite database: startup backup, numbered migrations, connections (ADR-009)."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .errors import AppError

DATABASE_PATH = Path(__file__).resolve().parents[2] / "data" / "recommender.db"
MIGRATIONS = Path(__file__).parent / "migrations"


def prepare(path: Path, backups_to_keep: int, migrations: Path = MIGRATIONS) -> None:
    """Run once at startup, before anything else opens the database: back it up, then bring it up to date."""
    if path.exists():
        backup(path, backups_to_keep)
    migrate(path, migrations)


def is_current(path: Path) -> bool:
    """Whether a command that only reads can use it as it is, without another backup."""
    if not path.exists():
        return False
    with closing(connect(path)) as connection:
        return connection.execute("PRAGMA user_version").fetchone()[0] == len(list(MIGRATIONS.glob("*.sql")))


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")  # off by default, and set per connection
    return connection


def backup(path: Path, keep: int) -> Path:
    """Copy the database into backups/ beside it, one copy for each day, then remove all but the newest `keep`.

    One a day, so a busy afternoon doesn't push out the older days. The copy is checked first,
    so a damaged database never pushes out a good backup.
    """
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{path.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    unfinished = target.with_suffix(".tmp")
    try:
        with closing(sqlite3.connect(path, timeout=10)) as source, closing(sqlite3.connect(unfinished)) as copy:
            source.execute("SELECT 1 FROM sqlite_master").fetchone()  # fails if locked; backup() would retry forever
            source.backup(copy)
            healthy = copy.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError as error:
        if isinstance(error, sqlite3.OperationalError):  # locked or disk full, not damaged
            unfinished.unlink(missing_ok=True)
            raise
        healthy = False
    if not healthy:
        unfinished.unlink(missing_ok=True)
        raise AppError(f"The database {path} is damaged. Your earlier backups are untouched in {folder}.")
    unfinished.replace(target)
    day = target.name[:len(f"{path.stem}-20010203")]
    for earlier in set(folder.glob(f"{day}-*.db")) - {target}:
        earlier.unlink()
    # Only what this function made: a copy with a name of its own, such as "before-cleanup", is the reader's to delete
    for old in sorted(folder.glob(f"{path.stem}-[0-9]*.db"))[:-keep]:
        old.unlink()
    return target


def migrate(path: Path, migrations: Path = MIGRATIONS) -> None:
    """Apply the numbered .sql files this database hasn't had yet. Each one applies fully or not at all."""
    files = sorted(migrations.glob("*.sql"))
    numbers = [int(file.name.split("_")[0]) for file in files]
    if numbers != list(range(1, len(files) + 1)):
        raise ValueError(f"Migrations must be numbered 1, 2, 3... without gaps or repeats, not {numbers}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as connection:
        current = connection.execute("PRAGMA user_version").fetchone()[0]
        if current > len(files):
            raise AppError("This database was made by a newer version of the app. Update the app, then try again.")
        connection.execute("PRAGMA journal_mode = WAL")
        for number, file in list(zip(numbers, files, strict=True))[current:]:
            sql = file.read_text(encoding="utf-8")
            # If a statement fails, closing the connection rolls the open transaction back.
            connection.executescript(f"BEGIN IMMEDIATE;\n{sql}\n;PRAGMA user_version = {number};\nCOMMIT;")
