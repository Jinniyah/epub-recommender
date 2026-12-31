"""People and series, and the other names they go by (ADR-004)."""
from __future__ import annotations

import sqlite3

from .common.normalize import author_key, series_key
from .errors import AppError

# For a query on `work w`: its authors, the first on the cover first
AUTHORS = """(SELECT group_concat(name, '; ') FROM (SELECT p.name FROM work_author a JOIN person p ON p.id = a.person_id
                                                       WHERE a.work_id = w.id ORDER BY a.position))"""


def natural(name: str) -> str:
    """"Doe, Ann" as "Ann Doe". A name with more or fewer commas stays as it is."""
    parts = name.split(", ")
    return f"{parts[1]} {parts[0]}" if len(parts) == 2 else name


def add_person(con: sqlite3.Connection, name: str) -> int:
    """The person with this name or alias, added if new."""
    if known := find_person(con, name):
        return known
    person = con.execute("INSERT INTO person (name) VALUES (?)", (name,)).lastrowid
    add_person_alias(con, person, name)
    return person


def find_person(con: sqlite3.Connection, name: str) -> int | None:
    row = con.execute("SELECT person_id FROM person_alias WHERE key = ?", (author_key(name),)).fetchone()
    return row[0] if row else None


def add_person_alias(con: sqlite3.Connection, person: int, name: str) -> None:
    """Add a pen name or another spelling. A name that already belongs to someone else is refused."""
    owner = find_person(con, name)
    if owner is None:
        con.execute("INSERT INTO person_alias (key, person_id, name) VALUES (?, ?, ?)", (author_key(name), person, name))
    elif owner != person:
        raise AppError(f"\"{name}\" is already a name of another author. Remove it there first.")


def rename_person(con: sqlite3.Connection, person: int, name: str) -> None:
    """Prefer another name. The old one stays an alias."""
    add_person_alias(con, person, name)
    con.execute("UPDATE person SET name = ? WHERE id = ?", (name, person))


def merge_people(con: sqlite3.Connection, person: int, into: int) -> None:
    """Two names turned out to be one person. `into` keeps its preferred name."""
    if person == into:
        return
    con.execute("UPDATE person_alias SET person_id = ? WHERE person_id = ?", (into, person))
    con.execute("UPDATE OR IGNORE work_author SET person_id = ? WHERE person_id = ?", (into, person))
    con.execute("DELETE FROM work_author WHERE person_id = ?", (person,))  # works that already had both
    con.execute("INSERT OR IGNORE INTO series_person SELECT series_id, ? FROM series_person WHERE person_id = ?",
                (into, person))
    con.execute("DELETE FROM person WHERE id = ?", (person,))


def separate(con: sqlite3.Connection, name: str) -> int:
    """Undo a wrong merge: the name becomes a person of its own again."""
    con.execute("DELETE FROM person_alias WHERE key = ?", (author_key(name),))
    return add_person(con, name)


def author_aliases(con: sqlite3.Connection) -> dict[str, str]:
    """Each name's key with the key of the preferred name, as `matcher.identify` needs it."""
    rows = con.execute("SELECT a.key, p.name FROM person_alias a JOIN person p ON p.id = a.person_id")
    return {key: author_key(name) for key, name in rows}


def add_series(con: sqlite3.Connection, name: str) -> int:
    """Always a new series: the same name can belong to two authors, so look with `find_series` first."""
    series = con.execute("INSERT INTO series (name) VALUES (?)", (name,)).lastrowid
    add_series_alias(con, series, name)
    return series


def add_series_alias(con: sqlite3.Connection, series: int, name: str) -> None:
    con.execute("INSERT OR IGNORE INTO series_alias (series_id, key, name) VALUES (?, ?, ?)",
                (series, series_key(name), name))


def find_series(con: sqlite3.Connection, name: str) -> list[int]:
    """Every series that goes by this name."""
    return [row[0] for row in con.execute("SELECT series_id FROM series_alias WHERE key = ? ORDER BY series_id",
                                          (series_key(name),))]
