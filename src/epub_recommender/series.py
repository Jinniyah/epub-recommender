"""Series: which works belong to one, at what number, and the list where a person corrects them (ADR-004).

Names that differ only in small ways are one series already. For other similar names the list asks whether they are
the same series, or one is part of the other. Nothing is joined without an answer.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from . import corrections, libib, names, reports, series_numbers
from .catalog import SOURCES
from .common.normalize import series_key, title_key
from .errors import AppError

FILE = "series.csv"
NAME, AUTHOR, BOOKS, NUMBERS, PREFERRED, PART_OF, START, SUGGESTION, SUGGESTION_AUTHOR, ANSWER = COLUMNS = (
    "Series", "Author", "Books", "Numbers", "Preferred name", "Part of", "Start with",
    "May be the same as, or part of", "Its author", "Answer (same, part or no)")
ANSWERS = ("", "same", "part", "no")
SIMILAR = 88


@dataclass(frozen=True)
class _Mention:
    """One copy, Libib row or book read elsewhere that says which series a work is in."""
    series: int
    number: float | None
    source: str
    present: bool


# ---- Placing works in series, on every scan

def place_works(con: sqlite3.Connection) -> None:
    """Set the series, number and reading order of every work. What the reader corrected goes first."""
    with con:
        _join_same_names(con)
        mentions = _mentions(con)
        accepted = series_numbers.accepted_numbers(con)
        parents = dict(con.execute("SELECT id, parent_id FROM series").fetchall())
        works = con.execute("SELECT * FROM work ORDER BY id").fetchall()
        orders = {row["work_id"]: (row["order_code"], row["order_number"]) for row in con.execute(
            "SELECT * FROM copy WHERE order_number IS NOT NULL ORDER BY status = 'present', id DESC")}
        places = {work["id"]: _place(mentions[work["id"]], parents, accepted.get(work["id"])) for work in works}
        for work, changes in corrections.by_work(con).items():
            places[work] = _corrected(con, work, places[work], changes)
        series_numbers.ask_which(con, {work: said for work, (series, _source, _number, source) in places.items()
                                       if source in (None, "authority") and len(said := _numbers_said(mentions[work], series)) > 1})
        universes = _universes(con, places, orders, parents)
        for work in works:
            place, order = places[work["id"]], orders.get(work["id"], (None, None))
            if place[0] is None and place[1] != "manual" and (universe := universes.get((order[0], _first_author(con, work["id"])))):
                place = (universe, "filename", None, None)  # a book in the universe, but in none of its series
            new = (*place, *order)
            if new != tuple(work[column] for column in (
                    "series_id", "series_source", "series_number", "series_number_source", "order_code", "order_number")):
                con.execute("UPDATE work SET series_id = ?, series_source = ?, series_number = ?, series_number_source = ?,"
                            " order_code = ?, order_number = ? WHERE id = ?", (*new, work["id"]))


def _join_same_names(con: sqlite3.Connection) -> None:
    """One author and one name is one series. There can be two after two spellings of the author were joined."""
    while pair := con.execute("""
            SELECT a.series_id, b.series_id FROM series_alias a JOIN series_alias b ON b.key = a.key AND b.series_id > a.series_id
            JOIN series_person p ON p.series_id = a.series_id JOIN series_person q USING (person_id)
            WHERE q.series_id = b.series_id
              AND (a.series_id, b.series_id) NOT IN (SELECT one_id, other_id FROM different_series)""").fetchone():
        merge(con, pair[1], pair[0])


def _mentions(con: sqlite3.Connection) -> dict[int, list[_Mention]]:
    """What the copies and Libib rows of each work say, the most trusted first, and the reader about a book read elsewhere.

    New series are added.
    """
    said: dict[int, list[tuple[str, float | None, str, bool]]] = defaultdict(list)
    for copy in sorted(con.execute("SELECT * FROM copy WHERE series IS NOT NULL").fetchall(), key=lambda copy: (
            copy["status"] != "present", SOURCES.index(copy["series_source"] or "libib"),
            copy["version_kind"] != "original", copy["id"])):
        said[copy["work_id"]].append((copy["series"], copy["series_number"], copy["series_source"] or "libib",
                                      copy["status"] == "present"))
    known = libib.known_series(con)
    for work, data in con.execute("SELECT work_id, data FROM libib_row WHERE work_id IS NOT NULL ORDER BY libib_id"):
        book = libib.describe(json.loads(data), known)
        if book.series and series_key(book.series):
            said[work].append((book.series, book.number, "libib", True))

    for work, name, number in con.execute("SELECT work_id, series, series_number FROM read_elsewhere WHERE series IS NOT NULL"):
        if series_key(name):  # what the reader typed only counts as long as no file or Libib says more
            said[work].append((name, number, "manual", False))

    authors = defaultdict(list)
    for work, person in con.execute("SELECT work_id, person_id FROM work_author ORDER BY work_id, position"):
        authors[work].append(person)
    now = dict(con.execute("SELECT id, series_id FROM work").fetchall())
    found = defaultdict(list)
    # Works by several authors first: they show that a series belongs to all of them
    for work in sorted(said, key=lambda work: (-len(authors[work]), work)):
        for name, *rest in said[work]:
            found[work].append(_Mention(_series_for(con, name, authors[work], now[work]), *rest))
    return found


def _series_for(con: sqlite3.Connection, name: str, people: list[int], now: int | None) -> int:
    same_name = names.find_series(con, name)
    if now in same_name:
        series = now
    else:
        series = next((s for s in same_name if _people(con, s) & set(people)), None) or names.add_series(con, name)
    con.executemany("INSERT OR IGNORE INTO series_person VALUES (?, ?)", [(series, person) for person in people])
    return series


def _corrected(con: sqlite3.Connection, work: int, place: tuple, changes: dict[str, Any]) -> tuple:
    """The place with the reader's corrections. A number that the reader isn't sure of stays unknown."""
    series, source, number, number_source = place
    row = con.execute("SELECT name FROM series WHERE id = ?", (series,)).fetchone()
    corrections.keep_default(con, work, "series", row[0] if row else "", source)
    corrections.keep_default(con, work, "number", number, number_source)
    if "series" in changes:
        people = [person for (person,) in con.execute("SELECT person_id FROM work_author WHERE work_id = ? ORDER BY position", (work,))]
        now = con.execute("SELECT series_id FROM work WHERE id = ?", (work,)).fetchone()[0]
        series, source, number, number_source = (_series_for(con, changes["series"], people, now) if changes["series"] else None,
                                                 "manual", None, None)
    if "number" in changes and series is not None:
        number, number_source = changes["number"], "manual"
    return series, source, number, number_source


def _place(mentions: list[_Mention], parents: dict[int, int | None], accepted: float | None) -> tuple:
    """Series, its source, number, its source. Between a series and the universe it's in, the series wins.

    `accepted` is a number that a person agreed with. One number that the files and Libib agree on goes first.
    """
    above = {parent for mention in mentions for parent in _above(mention.series, parents)}
    chosen = next((mention for mention in mentions if mention.series not in above), None)
    series, source = (chosen.series, chosen.source) if chosen else (None, None)
    said = _numbers_said(mentions, series)
    if len(said) == 1:
        return series, source, *said.popitem()
    if series is not None and accepted is not None:
        return series, source, accepted, "authority"
    return series, source, None, None


def _numbers_said(mentions: list[_Mention], series: int | None) -> dict[float, str]:
    """Each number the copies and Libib give, with its best source. A missing copy only counts if nothing else has one."""
    numbered = [m for m in mentions if m.series == series and m.number is not None]
    found: dict[float, str] = {}
    for mention in [m for m in numbered if m.present] or numbered:
        found.setdefault(mention.number, mention.source)
    return found


def _universes(con: sqlite3.Connection, places: dict[int, tuple], orders: dict[int, tuple],
               parents: dict[int, int | None]) -> dict[tuple, int]:
    """For a reading-order code and author, the universe of the series it runs through, if they agree on one."""
    found = defaultdict(set)
    for work, (code, _number) in orders.items():
        if (parent := parents.get(places[work][0])) is not None:
            found[code, _first_author(con, work)].add(parent)
    return {key: universes.pop() for key, universes in found.items() if len(universes) == 1}


def _first_author(con: sqlite3.Connection, work: int) -> int | None:
    row = con.execute("SELECT person_id FROM work_author WHERE work_id = ? ORDER BY position", (work,)).fetchone()
    return row[0] if row else None


def _people(con: sqlite3.Connection, series: int) -> set[int]:
    return {row[0] for row in con.execute("SELECT person_id FROM series_person WHERE series_id = ?", (series,))}


def _above(series: int | None, parents: dict[int, int | None]) -> list[int]:
    above = []
    while (series := parents.get(series)) is not None:
        above.append(series)
    return above


# ---- The list, written after every scan

def update_list(con: sqlite3.Connection, path: Path) -> int:
    """Write every series, open questions first. Returns how many questions there are."""
    rows, listed = [], []
    series = {row["id"]: row for row in con.execute("SELECT * FROM series")}
    titles = dict(con.execute("SELECT id, title FROM work").fetchall())
    used = _names_used(con)
    questions = _look_alikes(con, series, used)
    parents = {row["parent_id"] for row in series.values()}
    for number, row in series.items():
        spellings = used.get(number, {})
        if not spellings and number not in parents:
            continue  # its books were renamed or moved to another series
        listed.append((titles.get(row["entry_work_id"], ""), number))
        for name in list(spellings) or [row["name"]]:
            other = questions.get(number) if series_key(name) == series_key(row["name"]) or len(spellings) == 1 else None
            rows.append({
                NAME: name, AUTHOR: _main_author(con, number), BOOKS: len(spellings.get(name, ())),
                NUMBERS: _numbers(con, number), PREFERRED: row["name"],
                PART_OF: series[row["parent_id"]]["name"] if row["parent_id"] else "",
                START: titles.get(row["entry_work_id"], ""), SUGGESTION: series[other]["name"] if other else "",
                SUGGESTION_AUTHOR: _main_author(con, other) if other else ""})
    rows.sort(key=lambda row: (not row[SUGGESTION], row[AUTHOR].lower(), row[PREFERRED].lower(), row[NAME].lower()))
    reports.write(path, COLUMNS, rows)
    with con:
        con.executemany("UPDATE series SET listed_start = ? WHERE id = ?", listed)
    return sum(row[SUGGESTION] != "" for row in rows)


def _names_used(con: sqlite3.Connection) -> dict[int, dict[str, set[int]]]:
    """For each series, its names as the copies spell them, with the works under each."""
    spelled: dict[tuple[int, str], Counter[str]] = defaultdict(Counter)
    works = defaultdict(set)
    for work, name in con.execute("SELECT work_id, series FROM copy WHERE series IS NOT NULL ORDER BY id"):
        for series in names.find_series(con, name):
            if _people(con, series) & {row[0] for row in con.execute(
                    "SELECT person_id FROM work_author WHERE work_id = ?", (work,))}:
                spelled[series, series_key(name)][name] += 1
                works[series, series_key(name)].add(work)
    used = defaultdict(dict)
    for (series, key), spellings in spelled.items():
        used[series][spellings.most_common(1)[0][0]] = works[series, key]
    return used


def _look_alikes(con: sqlite3.Connection, series: dict[int, sqlite3.Row],
                 used: dict[int, dict[str, set[int]]]) -> dict[int, int]:
    """For the smaller of two series, the one it may be the same as or part of.

    They have the same author and a similar name or a book in common, or the same name and different authors.
    """
    parents = {number: row["parent_id"] for number, row in series.items()}
    answered = {tuple(row) for row in con.execute("SELECT one_id, other_id FROM different_series")}
    books = {number: set().union(*spellings.values()) for number, spellings in used.items()}
    together = defaultdict(set)
    for number in books:
        for person in _people(con, number):
            together[person].add(number)
        together[series_key(series[number]["name"])].add(number)
    found: dict[int, tuple[float, int, int]] = {}
    for one, other in {pair for group in together.values() for pair in combinations(sorted(group), 2)}:
        if (one, other) in answered or {one, *_above(one, parents)} & {other, *_above(other, parents)}:
            continue
        score = 100 if books[one] & books[other] else _similar(series[one]["name"], series[other]["name"])
        if score:
            small, big = sorted((one, other), key=lambda number: (len(books[number]), -number))
            found[small] = max(found.get(small, (0, 0, 0)), (score, len(books[big]), big))
    return {small: big for small, (_score, _books, big) in found.items()}


def _similar(one: str, other: str) -> float:
    """0 if the names aren't alike. A name inside the other, such as "Lantern" in "Lantern Lakes", is alike."""
    one, other = series_key(one), series_key(other)
    score = fuzz.ratio(one, other)
    if set(one.split()) <= set(other.split()) or set(other.split()) <= set(one.split()):
        return max(score, SIMILAR)
    return score if score >= SIMILAR else 0


def _main_author(con: sqlite3.Connection, series: int) -> str:
    row = con.execute("""SELECT p.name FROM series_person sp JOIN person p ON p.id = sp.person_id
                         LEFT JOIN work_author a ON a.person_id = p.id
                         LEFT JOIN work w ON w.id = a.work_id AND w.series_id = sp.series_id
                         WHERE sp.series_id = ? GROUP BY p.id ORDER BY count(w.id) DESC, p.id""", (series,)).fetchone()
    return row[0] if row else ""


def _numbers(con: sqlite3.Connection, series: int) -> str:
    """Such as "1-3, 5, 2 unknown"."""
    numbers = [row[0] for row in con.execute("SELECT series_number FROM work WHERE series_id = ? ORDER BY 1", (series,))]
    runs: list[list[float]] = []
    for number in sorted({number for number in numbers if number is not None}):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    parts = [f"{run[0]:g}" if len(run) == 1 else f"{run[0]:g}-{run[-1]:g}" for run in runs]
    if unknown := numbers.count(None):
        parts.append(f"{unknown} unknown")
    return ", ".join(parts)


# ---- Reading the list back, before the next scan

def apply_edits(con: sqlite3.Connection, path: Path) -> None:
    """Save what was changed in the list. All of it or, with something unclear, nothing."""
    if not path.exists():
        return
    rows = reports.read_edited(path, COLUMNS)
    before = {row["id"]: dict(row) for row in con.execute(
        "SELECT s.*, p.name AS parent, coalesce(s.listed_start, w.title, '') AS listed FROM series s"
        " LEFT JOIN series p ON p.id = s.parent_id LEFT JOIN work w ON w.id = s.entry_work_id")}
    found = [(row, _find(con, row[NAME], row[AUTHOR]), _find(con, row[SUGGESTION], row[SUGGESTION_AUTHOR]))
             for row in rows]
    merged: dict[int, int] = {}

    def now(series: int) -> int:
        while series in merged:
            series = merged[series]
        return series

    try:
        with con:
            for row, series, other in found:
                if series is None:
                    continue  # the author list was changed too: the next list has the new names
                into = _answer(con, row, now(series), now(other) if other else None)
                if into is None and (name := row[PREFERRED].strip()) and name != before[series]["name"]:
                    into = _rename(con, now(series), name, row[AUTHOR])
                if into is not None and into != now(series):
                    merge(con, now(series), into)
                    merged[now(series)] = into
            for row, series, _other in found:  # when every name is final
                if series is None:
                    continue
                if row[PART_OF].strip() != (before[series]["parent"] or ""):
                    _set_parent(con, now(series), row[PART_OF].strip(), row[AUTHOR])
                if row[START].strip() != before[series]["listed"]:
                    _set_start(con, now(series), row[START].strip())
    except sqlite3.IntegrityError as error:
        if "inside itself" not in str(error):
            raise
        raise AppError("In the series list, a series would be part of itself. Check the \"Part of\" column.") from None


def merge(con: sqlite3.Connection, series: int, into: int) -> None:
    """Two series turned out to be one. `into` keeps its name, parent and start."""
    con.execute("UPDATE series SET parent_id = (SELECT parent_id FROM series WHERE id = ?) WHERE id = ? AND parent_id = ?",
                (series, into, series))
    con.execute("UPDATE series SET parent_id = ? WHERE parent_id = ?", (into, series))
    con.execute("UPDATE work SET series_id = ? WHERE series_id = ?", (into, series))
    con.execute("UPDATE series SET entry_work_id = (SELECT entry_work_id FROM series WHERE id = ?)"
                " WHERE id = ? AND entry_work_id IS NULL", (series, into))
    con.execute("UPDATE series SET any_order = 1 WHERE id = ? AND (SELECT any_order FROM series WHERE id = ?)", (into, series))
    con.execute("INSERT OR IGNORE INTO series_alias SELECT ?, key, name FROM series_alias WHERE series_id = ?", (into, series))
    con.execute("INSERT OR IGNORE INTO series_person SELECT ?, person_id FROM series_person WHERE series_id = ?",
                (into, series))
    con.execute("UPDATE wish_list SET series_id = ? WHERE series_id = ?", (into, series))
    con.execute("DELETE FROM series WHERE id = ?", (series,))


def _find(con: sqlite3.Connection, name: str, author: str) -> int | None:
    person = names.find_person(con, author)
    return next((series for series in names.find_series(con, name) if person in _people(con, series)), None)


def _answer(con: sqlite3.Connection, row: dict[str, str], series: int, other: int | None) -> int | None:
    """Do what the answer says. Returns the series to merge into, if it's the same one."""
    answer = row[ANSWER].strip().lower()
    if answer not in ANSWERS:
        raise AppError(f"The answer for \"{row[NAME]}\" in the series list must be same, part or no, not \"{row[ANSWER]}\".")
    if not answer or series == other:
        return None
    if other is None:
        if answer == "no" and series_key(row[NAME]) != series_key(row[PREFERRED]):
            _separate(con, series, row[NAME], names.find_person(con, row[AUTHOR]))
        return None
    if answer == "same":
        return other
    if answer == "part":
        con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (other, series))
    else:
        con.execute("INSERT OR IGNORE INTO different_series VALUES (?, ?)", sorted((series, other)))
    return None


def _rename(con: sqlite3.Connection, series: int, name: str, author: str) -> int | None:
    """Prefer another name. Returns the series that already has it, if there is one."""
    if "?" in name:
        raise AppError("The series list was saved in a way that loses some letters. "
                       "In Excel, use Save As and choose \"CSV UTF-8\".")
    owner = _find(con, name, author)
    if owner not in (None, series):
        return owner
    names.add_series_alias(con, series, name)
    con.execute("UPDATE series SET name = ? WHERE id = ?", (name, series))
    return None


def _separate(con: sqlite3.Connection, series: int, name: str, person: int | None) -> None:
    """Undo a wrong merge: this name becomes a series of its own again."""
    con.execute("DELETE FROM series_alias WHERE series_id = ? AND key = ?", (series, series_key(name)))
    own = names.add_series(con, name)
    con.execute("INSERT INTO series_person VALUES (?, ?)", (own, person))
    con.execute("INSERT INTO different_series VALUES (?, ?)", (series, own))


def _set_parent(con: sqlite3.Connection, series: int, name: str, author: str) -> None:
    parent = None
    if name:
        parent = _find(con, name, author)
        if parent is None:
            parent = names.add_series(con, name)
            con.execute("INSERT INTO series_person SELECT ?, person_id FROM series_person WHERE series_id = ?",
                        (parent, series))
    con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (parent, series))


def _set_start(con: sqlite3.Connection, series: int, title: str) -> None:
    works = con.execute("""
        WITH RECURSIVE inside(id) AS (SELECT ? UNION SELECT s.id FROM series s JOIN inside ON s.parent_id = inside.id)
        SELECT id, title_key FROM work WHERE series_id IN (SELECT id FROM inside) ORDER BY id""", (series,))
    start = next((work["id"] for work in works if work["title_key"] == title_key(title)), None) if title else None
    if title and start is None:
        raise AppError(f"In the series list, \"{title}\" isn't the title of a book in that series.")
    con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (start, series))
