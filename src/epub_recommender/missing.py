"""Books that are missing from the reader's series: they own a later one, but not this one (SER-7).

Titles aren't looked up: Open Library knew none of 40 (ADR-011). The reader can type them on the wish list.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from typing import NamedTuple

from . import history, names, wish_list
from .lookup import places

LAST = 200  # a higher number is a year or an issue, not a place in a series of books


class Gap(NamedTuple):
    number: int
    title: str | None  # known if the book was in the library before
    wish: int | None  # its number on the wish list


class Series(NamedTuple):
    id: int
    name: str
    started: bool
    any_order: bool  # so no missing book holds the reader up
    gaps: list[Gap]


def find(con: sqlite3.Connection, series: int | None = None) -> list[Series]:
    """Every series with a gap, by name, or only this one. A place that isn't known, or like 2.5, is never a gap."""
    owned, titles = defaultdict(list), {}
    for row in con.execute("""SELECT w.series_id, w.series_number, w.title, max(c.series_last_number) AS last_number,
                                    c.id IS NOT NULL AS owned
                              FROM work w LEFT JOIN copy c ON c.work_id = w.id AND c.status = 'present'
                              WHERE w.series_number IS NOT NULL AND (?1 IS NULL OR w.series_id = ?1) GROUP BY w.id""", (series,)):
        if row["owned"]:
            owned[row["series_id"]].append((row["series_number"], row["last_number"]))
        else:
            titles[row["series_id"], row["series_number"]] = row["title"]
    begun = {work for work, reading in history.readings(con).items() if reading.begun}
    started = {row["series_id"] for row in con.execute("SELECT id, series_id FROM work WHERE series_id IS NOT NULL") if row["id"] in begun}
    wished = {(item["series_id"], item["series_number"]): item["id"] for item in wish_list.items(con) if item["series_id"]}
    found = []
    for number, name, any_order in con.execute("SELECT id, name, any_order FROM series ORDER BY name COLLATE NOCASE, id").fetchall():
        have = {place for place in places(owned[number]) if place <= LAST}
        gaps = [Gap(place, titles.get((number, place)), wished.get((number, place)))
                for place in range(1, int(max(have, default=0)) + 1) if place not in have]
        if gaps:
            found.append(Series(number, name, number in started, bool(any_order), gaps))
    return found


def author_of(con: sqlite3.Connection, series: int) -> str:
    """As it is written on the wish list."""
    return " and ".join(names.natural(name) for (name,) in con.execute(
        "SELECT p.name FROM series_person s JOIN person p ON p.id = s.person_id WHERE s.series_id = ? ORDER BY p.name", (series,)))
