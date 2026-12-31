"""Lists of books in the reader's own order (UI-3, TRK-7). What belongs in a list is decided elsewhere; this only keeps the order."""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence

READING, TBR = "reading", "tbr"


def arranged(con: sqlite3.Connection, name: str, works: Sequence[int]) -> list[int]:
    """`works` in the reader's order. Those without a place yet come first, in the order given."""
    places = dict(con.execute("SELECT work_id, place FROM list_item WHERE list = ?", (name,)).fetchall())
    return sorted(works, key=lambda work: places.get(work, 0))


def listed(con: sqlite3.Connection, name: str) -> list[int]:
    """Every book that has a place in this list."""
    return [work for (work,) in con.execute("SELECT work_id FROM list_item WHERE list = ? ORDER BY place, work_id", (name,))]


def with_moved(order: Sequence[int], item: int, place: int) -> list[int]:
    """The order with one item, old or new, at this place from 1."""
    others = [other for other in order if other != item]
    return [*others[:place - 1], item, *others[place - 1:]]


def move(con: sqlite3.Connection, name: str, works: Sequence[int], work: int, place: int) -> None:
    """Puts a book at this place, from 1, in the whole list `works`. It can be a new one."""
    con.executemany("INSERT OR REPLACE INTO list_item (list, work_id, place) VALUES (?, ?, ?)",
                    [(name, other, number) for number, other in enumerate(with_moved(works, work, place), 1)])


def forget(con: sqlite3.Connection, name: str, work: int) -> None:
    """The next time this book is in the list, it comes first again."""
    con.execute("DELETE FROM list_item WHERE list = ? AND work_id = ?", (name, work))
