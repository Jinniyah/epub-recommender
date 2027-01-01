"""Three picks for today, one of each kind, at random from what the reader owns and hasn't read (EXP-1). No AI is asked.

Every pick is logged, and today's picks are read back from that log. So they stay the same all day, and Undo brings one back.
"""
from __future__ import annotations

import json
import random
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import date
from typing import NamedTuple

from . import filters, history, picks, tastes, wishes
from .config import Config
from .errors import AppError
from .ranking import Pick

TBR_CHANCE = 1 / 3  # that a new pick comes from the TBR list, if a book on it has the right genre


class Slot(NamedTuple):
    name: str  # as in the settings
    pick: Pick | None  # None if there is nothing to show
    others: bool = False  # whether there is another book to show instead


def today(con: sqlite3.Connection, settings: Config, day: date, chance: random.Random) -> list[Slot]:
    slots = []
    for name, books in _pools(con, settings).items():
        shown = next((work for work in _logged(con, name, day) if work in books), None)
        if shown is None and books:
            shown = _choose(con, books, chance)
            _log(con, name, shown, day, asked=False)
        slots.append(Slot(name, books[shown] if shown else None, len(books) > 1))
    return slots


def another(con: sqlite3.Connection, settings: Config, names: Collection[str], day: date, chance: random.Random) -> int:
    """Other books in these slots. Returns what `back` needs."""
    [before] = con.execute("SELECT coalesce(max(id), 0) FROM event_log").fetchone()
    pools, changed = _pools(con, settings), False
    for slot in today(con, settings, day, chance):
        if slot.name in names and slot.pick and slot.others:
            _log(con, slot.name, _choose(con, pools[slot.name], chance, slot.pick.work_id), day, asked=True)
            changed = True
    if not changed:
        raise AppError("There is no other book to show here.")
    return before


def back(con: sqlite3.Connection, before: int, day: date) -> None:
    """The picks from before `another`."""
    with con:
        con.execute("UPDATE event_log SET kind = 'daily_undone' WHERE kind = 'daily' AND id > ? AND detail ->> 'day' = ?",
                    (before, day.isoformat()))


def genres(name: str) -> set[str]:
    """What a slot such as "mystery or suspense" means in a profile."""
    return {trait.removeprefix("genre:") for part in name.split(" or ") for trait in tastes.traits_in(part) if trait.startswith("genre:")}


def _pools(con: sqlite3.Connection, settings: Config) -> dict[str, dict[int, Pick]]:
    """The books each slot can show. Only the main genre counts."""
    silent, preferences = wishes.silent(), settings.preferences
    profiles = filters.choose(con, silent, preferences).profiles
    loved = {work for works in tastes.find_loved(con, preferences).values() for work in works}
    allowed = picks.in_reading_order(con, [Pick(work, 0.0, [], []) for work in profiles], silent, loved)
    pools: dict[str, dict[int, Pick]] = {}
    free = picks.any_order(con)
    for name in settings.app.daily_picks:
        wanted = genres(name)
        taken = {work for pool in pools.values() for work in pool}
        series = {free[work] for work in taken if work in free}  # one slot at most shows a book of such a series
        pools[name] = {pick.work_id: pick for pick in allowed
                       if profiles[pick.work_id]["genre_primary"] in wanted and pick.work_id not in taken
                       and free.get(pick.work_id) not in series}
    return pools


def _choose(con: sqlite3.Connection, books: Collection[int], chance: random.Random, instead_of: int = 0) -> int:
    """No book comes back before every other one had its turn. A higher place on the TBR list gives a better chance."""
    turns = Counter(work for (work,) in con.execute("SELECT work_id FROM event_log WHERE kind IN ('daily', 'daily_undone')"))
    left = [work for work in books if work != instead_of]
    fewest = min(turns[work] for work in left)
    fresh = [work for work in left if turns[work] == fewest]
    listed = [work for work in history.tbr(con) if work in fresh]
    if listed and chance.random() < TBR_CHANCE:
        return chance.choices(listed, [len(listed) - place for place in range(len(listed))])[0]
    free, groups = picks.any_order(con), defaultdict(list)
    for work in fresh:  # a long series that can be read in any order has no better chance than one book
        groups[free.get(work, -work)].append(work)
    return chance.choice(chance.choice(list(groups.values())))


def _logged(con: sqlite3.Connection, name: str, day: date) -> list[int]:
    """The slot's picks of today since the reader last asked for another, oldest first.

    So a pick that was read makes way for a new one, and comes back when that is undone.
    """
    rows = con.execute("""SELECT work_id, detail ->> 'asked' FROM event_log
                          WHERE kind = 'daily' AND detail ->> 'day' = ? AND detail ->> 'slot' = ? ORDER BY id""",
                       (day.isoformat(), name)).fetchall()
    first = max((place for place, row in enumerate(rows) if row[1]), default=0)
    return [row[0] for row in rows[first:]]


def _log(con: sqlite3.Connection, name: str, work: int, day: date, asked: bool) -> None:
    with con:
        con.execute("INSERT INTO event_log (kind, work_id, detail) VALUES ('daily', ?, ?)",
                    (work, json.dumps({"day": day.isoformat(), "slot": name, "asked": asked})))
