"""Groups copies into works, so an ebook, an audiobook and a paperback of one story are one book (ADR-003).

Works keep their ID for good, because reading history hangs on it. The keys only find which copies belong together,
and may change when a name is corrected. Copies whose series numbers disagree are kept apart until a person decides.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from . import corrections, libib, matches, names
from .common.authors import split_authors
from .common.normalize import author_key, series_key, title_key

SOURCES = ("manual", "filename", "folder", "file", "libib")  # the most trusted name first
EVENTS = {"Completed": ("finished", "completed"), "Abandoned": ("didnt_finish", "completed"),
          "In progress": ("started", "began")}
DATE = re.compile(r"\d{4}-\d\d-\d\d")

Key = tuple[str, str]  # author and title


@dataclass
class Result:
    works: int = 0  # with at least one present copy
    copies: int = 0
    added: int = 0
    unsure: list[list[sqlite3.Row]] = field(default_factory=list)  # copies of a title with different series numbers


@dataclass
class _Group:
    """Copies of one book. Without a known author a copy is always alone."""
    keys: list[Key]
    copies: list[sqlite3.Row] = field(default_factory=list)


def update_works(con: sqlite3.Connection) -> Result:
    """Bring the works in line with the copies, then take over what Libib knows about reading. Safe to repeat."""
    aliases = names.author_aliases(con)
    with con:
        copies = con.execute("SELECT * FROM copy ORDER BY id").fetchall()
        corrected, apart = corrections.by_work(con), corrections.apart(con)
        groups, unsure = _groups(copies, aliases, matches.decisions(con, aliases), corrected)
        added = _assign(con, [part for group in groups for part in _keep_apart(group, apart)], corrected, apart)
        _link_originals(con)
        _link_omnibuses(con, aliases)
        _link_libib(con, aliases)
        _take_history(con, aliases)
    works, present = con.execute("SELECT count(DISTINCT work_id), count(*) FROM copy WHERE status = 'present'").fetchone()
    return Result(works, present, added, unsure)


def merge_works(con: sqlite3.Connection, work: int, into: int) -> None:
    """Two works turned out to be one. Everything known about `work` moves, so no history is lost."""
    for table in ("copy", "reading_event", "profile", "feedback", "event_log", "libib_row"):
        con.execute(f"UPDATE {table} SET work_id = ? WHERE work_id = ?", (into, work))
    # A description goes before "nothing found", and an answer before no answer. For the rest, what `into` has goes first.
    con.execute("""DELETE FROM work_description WHERE work_id = ? AND text IS NULL
                   AND EXISTS (SELECT 1 FROM work_description WHERE work_id = ? AND text IS NOT NULL)""", (into, work))
    con.execute("""DELETE FROM number_suggestion AS here WHERE work_id = ? AND accepted IS NULL
                   AND EXISTS (SELECT 1 FROM number_suggestion WHERE work_id = ? AND service = here.service AND number = here.number
                               AND accepted IS NOT NULL)""", (into, work))
    con.execute("""INSERT OR IGNORE INTO different_book SELECT min(book, ?1), max(book, ?1) FROM
                   (SELECT iif(one_id = ?2, other_id, one_id) AS book FROM different_book WHERE ?2 IN (one_id, other_id))
                   WHERE book <> ?1""",
                (into, work))
    for table in ("list_item", "correction", "work_description", "number_suggestion", "read_elsewhere"):
        con.execute(f"UPDATE OR IGNORE {table} SET work_id = ? WHERE work_id = ?", (into, work))
    con.execute("UPDATE series SET entry_work_id = ? WHERE entry_work_id = ?", (into, work))
    con.execute("DELETE FROM work WHERE id = ?", (work,))


def _keys(authors: Iterable[str], title: str, aliases: dict[str, str]) -> list[Key]:
    """One key per author: a book by two people may be filed under either of them."""
    keys = [author_key(author) for author in authors]
    return [(aliases.get(key, key), title_key(title)) for key in keys]


def _corrected_keys(copy: sqlite3.Row, changes: dict[str, Any], aliases: dict[str, str]) -> list[Key]:
    """A corrected book keeps its copies together, and a new file with the corrected name belongs to it too."""
    if not any(field in changes for field in corrections.NAMED):
        return []
    return _keys(changes.get("authors") or split_authors(copy["author"] or ""), changes.get("title", copy["title"]), aliases)


def _groups(copies: list[sqlite3.Row], aliases: dict[str, str], decided: dict[matches.Pair, bool],
            corrected: dict[int, dict[str, Any]]) -> tuple[list[_Group], list[list[sqlite3.Row]]]:
    """The groups, and the copies of each title whose numbers disagree, decided or not."""
    leader: dict[Key, Key] = {}

    def find(key: Key) -> Key:
        while leader.setdefault(key, key) != key:
            key = leader[key]
        return key

    known, groups, unsure = [], [], []
    for copy in copies:
        changes = corrected.get(copy["work_id"], {})
        keys = _keys(split_authors(copy["author"] or ""), copy["title"], aliases) + _corrected_keys(copy, changes, aliases)
        if not keys:
            groups.append(_Group([], [copy]))
            continue
        known.append((copy, keys))
        for key in keys[1:]:
            leader[find(key)] = find(keys[0])
    for (author, one, other), same in decided.items():
        if same:
            leader[find((author, other))] = find((author, one))
    together: dict[Key, _Group] = {}
    for copy, keys in known:
        group = together.setdefault(find(keys[0]), _Group([]))
        group.copies.append(copy)
        group.keys += [key for key in keys if key not in group.keys]
    for group in together.values():
        parts = _rejoined(_split(group), corrected)
        if len(parts) > 1:
            unsure.append(group.copies)
            if any(decided.get((author, title, title)) for author, title in group.keys):
                parts = [group]
        groups += parts
    return groups, unsure


def _split(group: _Group) -> list[_Group]:
    """One group, or one per number if the copies have different numbers in the same series."""
    places: dict[str, set[tuple]] = defaultdict(set)
    for copy in group.copies:
        if copy["series"] and copy["series_number"] is not None:
            places[series_key(copy["series"])].add((copy["series_number"], copy["series_last_number"]))
    unsure = {series for series, numbers in places.items() if len(numbers) > 1}
    parts: dict[object, _Group] = {}
    for copy in group.copies:
        series = series_key(copy["series"]) if copy["series"] else None
        place = (copy["series_number"], copy["series_last_number"]) if series in unsure else None
        parts.setdefault(place if place != (None, None) else None, _Group(group.keys)).copies.append(copy)
    return list(parts.values())


def _rejoined(parts: list[_Group], corrected: dict[int, dict[str, Any]]) -> list[_Group]:
    """The copies of a corrected book stay together, also if only some of their files have the corrected number yet."""
    for work in {copy["work_id"] for part in parts for copy in part.copies} & corrected.keys():
        first, *others = [part for part in parts if any(copy["work_id"] == work for copy in part.copies)]
        for other in others:
            first.copies += other.copies
        parts = [part for part in parts if part not in others]
    return parts


def _keep_apart(group: _Group, apart: dict[int, set[int]]) -> list[_Group]:
    """One group, or one for each of the books in it that the reader keeps apart."""
    works = {copy["work_id"] for copy in group.copies if copy["work_id"]}
    separate = sorted(work for work in works if apart.get(work, set()) & works)
    if not separate:
        return [group]
    parts = {work: _Group(group.keys) for work in separate}
    titles = {title_key(copy["title"]): copy["work_id"] for copy in group.copies if copy["work_id"] in parts}
    for copy in group.copies:  # a new one goes to the book that has a copy with its title
        parts.get(copy["work_id"], parts[titles.get(title_key(copy["title"]), separate[0])]).copies.append(copy)
    return list(parts.values())


def _assign(con: sqlite3.Connection, groups: list[_Group], corrected: dict[int, dict[str, Any]], apart: dict[int, set[int]]) -> int:
    """Give each group one work: the one its copies already have, else one that lost its copies, else a new one."""
    votes: dict[int, Counter[int]] = defaultdict(Counter)
    for number, group in enumerate(groups):
        for copy in group.copies:
            if copy["work_id"]:
                votes[copy["work_id"]][number] += 1
    owned: dict[int, list[int]] = defaultdict(list)
    for work, counts in sorted(votes.items()):
        owned[max(counts, key=lambda number: (counts[number], -number))].append(work)
    history = {row[0] for row in con.execute("SELECT work_id FROM reading_event UNION SELECT work_id FROM feedback")}
    by_key = _works_by_key(con)
    unused = {row[0] for row in con.execute(
        "SELECT id FROM work WHERE id NOT IN (SELECT work_id FROM copy WHERE work_id IS NOT NULL)")}

    added = 0
    for number, group in enumerate(groups):
        works = sorted(owned[number], key=lambda work: (work not in history, -votes[work][number], work))
        others = set().union(*(apart.get(work, set()) for work in works))
        without_copies = sorted(unused & set().union(*(by_key.get(key, set()) for key in group.keys)) - others)
        unused -= set(without_copies)
        works += without_copies
        if works:
            work, *others = works
            for other in others:
                merge_works(con, other, work)
        else:
            work = _new_work(con, group.copies[0]["title"], group.copies[0]["title_source"])
            added += 1
        con.executemany("UPDATE copy SET work_id = ? WHERE id = ? AND work_id IS NOT ?",
                        [(work, copy["id"], work) for copy in group.copies])
        _describe(con, work, group, corrected.get(work, {}))
    return added


def _new_work(con: sqlite3.Connection, title: str, source: str) -> int:
    return con.execute("INSERT INTO work (title, title_source, title_key) VALUES (?, ?, ?)",
                       (title, source, title_key(title))).lastrowid


def add_work(con: sqlite3.Connection, title: str, source: str, authors: list[str]) -> int:
    """A book without copies. If one turns up later, a scan finds this book by its author and title."""
    work = _new_work(con, title, source)
    _set_authors(con, work, authors, title_key(title))
    return work


def finder(con: sqlite3.Connection) -> Callable[[str, Iterable[str]], set[int]]:
    """Finds the books with a title and one of these authors, in the same way as a scan does for a new file."""
    works, aliases = _works_by_key(con), names.author_aliases(con)
    return lambda title, authors: set().union(*(works.get(key, ()) for key in _keys(authors, title, aliases)))


def _describe(con: sqlite3.Connection, work: int, group: _Group, changes: dict[str, Any]) -> None:
    """Title and authors from the copy with the most trusted name, unless the reader corrected them."""
    best = min(group.copies, key=lambda copy: (copy["status"] != "present", SOURCES.index(copy["title_source"]),
                                               copy["version_kind"] != "original", copy["id"]))
    authors = split_authors(best["author"] or "")
    for copy in group.copies:  # another copy may name a co-author
        authors += split_authors(copy["author"] or "")
    if changes:
        corrections.keep_default(con, work, "title", best["title"], best["title_source"])
        corrections.keep_default(con, work, "authors", list(dict.fromkeys(authors)), best["author_source"])
    title, source = (changes["title"], "manual") if "title" in changes else (best["title"], best["title_source"])
    set_names(con, work, title, source, changes.get("authors", authors))


def set_names(con: sqlite3.Connection, work: int, title: str, source: str, authors: list[str]) -> None:
    con.execute("UPDATE work SET title = ?1, title_source = ?2 WHERE id = ?3 AND (title, title_source) <> (?1, ?2)", (title, source, work))
    _set_authors(con, work, authors, title_key(title))


def _set_authors(con: sqlite3.Connection, work: int, authors: list[str], title: str) -> None:
    people = list(dict.fromkeys(names.add_person(con, author) for author in authors))
    now = [row[0] for row in con.execute("SELECT person_id FROM work_author WHERE work_id = ? ORDER BY position", (work,))]
    if people != now:
        con.execute("DELETE FROM work_author WHERE work_id = ?", (work,))
        con.executemany("INSERT INTO work_author (work_id, person_id, position) VALUES (?, ?, ?)",
                        [(work, person, place) for place, person in enumerate(people, start=1)])
    first = con.execute("SELECT name FROM person WHERE id = ?", people[:1]).fetchone() if people else None
    keys = (author_key(first[0]) if first else None, title)
    con.execute("UPDATE work SET author_key = ?, title_key = ? WHERE id = ? AND (author_key IS NOT ? OR title_key <> ?)",
                (*keys, work, *keys))


def _link_originals(con: sqlite3.Connection) -> None:
    """A cleaned ebook was made from the work's original ebook, if there is exactly one."""
    con.execute("""
        UPDATE copy SET derived_from_copy_id = (
            SELECT CASE count(*) WHEN 1 THEN min(original.id) END FROM copy AS original
            WHERE original.work_id = copy.work_id AND original.medium = 'ebook'
              AND original.version_kind = 'original' AND original.status = 'present')
        WHERE version_kind = 'cleaned'""")


def _link_omnibuses(con: sqlite3.Connection, aliases: dict[str, str]) -> None:
    """A file with a range such as #01-03 also contains the works at those places in the series."""
    def place(copy: sqlite3.Row) -> tuple[str, str]:
        author = author_key(split_authors(copy["author"])[0])
        return aliases.get(author, author), series_key(copy["series"])

    rows = [row for row in con.execute("SELECT * FROM copy WHERE series_number IS NOT NULL AND author IS NOT NULL")
            if split_authors(row["author"])]
    works = defaultdict(set)
    for copy in rows:
        if copy["series_last_number"] is None:
            works[place(copy)].add((copy["series_number"], copy["work_id"]))
    con.execute("DELETE FROM omnibus_work")
    con.executemany("INSERT OR IGNORE INTO omnibus_work (copy_id, work_id) VALUES (?, ?)", [
        (copy["id"], work) for copy in rows if copy["series_last_number"] is not None
        for number, work in works[place(copy)]
        if copy["series_number"] <= number <= copy["series_last_number"] and work != copy["work_id"]])


def _link_libib(con: sqlite3.Connection, aliases: dict[str, str]) -> None:
    """Link each row to its copy's work, or to the one work with the same author and title."""
    works = _works_by_key(con)
    series_names = libib.known_series(con)
    copies = {row[0]: row[1] for row in con.execute("SELECT libib_id, work_id FROM copy WHERE libib_id IS NOT NULL")}
    for row in con.execute("SELECT libib_id, data, work_id FROM libib_row").fetchall():
        work = copies.get(row["libib_id"])
        if work is None:
            book = libib.describe(json.loads(row["data"]), series_names)
            found = set().union(*(works[key] for key in _keys(book.authors, book.title, aliases) if key in works))
            if len(found) == 1:
                work = found.pop()
            elif not found or row["work_id"] in found:
                work = row["work_id"]  # nothing better is known
        if work != row["work_id"]:
            con.execute("UPDATE libib_row SET work_id = ? WHERE libib_id = ?", (work, row["libib_id"]))


def _works_by_key(con: sqlite3.Connection) -> defaultdict[Key, set[int]]:
    works: defaultdict[Key, set[int]] = defaultdict(set)
    for work, title, author in con.execute("SELECT w.id, w.title_key, p.name FROM work w"
                                           " JOIN work_author a ON a.work_id = w.id JOIN person p ON p.id = a.person_id"):
        works[author_key(author), title].add(work)
    for work, title, author in con.execute("SELECT c.work_id, c.title, p.name FROM copy c"
                                           " JOIN work_author a USING (work_id) JOIN person p ON p.id = a.person_id"
                                           " WHERE c.title IS NOT NULL"):
        works[author_key(author), title_key(title)].add(work)  # a copy can have another title than its work
    return works


def _take_history(con: sqlite3.Connection, aliases: dict[str, str]) -> None:
    """Turn each Libib status into one reading event. A book read elsewhere becomes a work without copies."""
    series_names = libib.known_series(con)
    works = _works_by_key(con)
    rows = con.execute("SELECT libib_id, data, work_id FROM libib_row WHERE NOT history_taken"
                       " AND data ->> 'status' IS NOT NULL ORDER BY data ->> 'completed' IS NULL, libib_id").fetchall()
    for row in rows:
        data = json.loads(row["data"])
        if data["status"] not in EVENTS:
            continue
        kind, dated = EVENTS[data["status"]]
        book = libib.describe(data, series_names)
        work = row["work_id"]
        if work is None:
            keys = _keys(book.authors, book.title, aliases)
            work = min(set().union(*(works[key] for key in keys)), default=None)
        if work is None:
            work = add_work(con, book.title, "libib", book.authors)
            for key in keys:
                works[key].add(work)
        if not con.execute("SELECT 1 FROM reading_event WHERE work_id = ? AND kind = ? AND source = 'libib'",
                           (work, kind)).fetchone():  # an ebook and an audiobook row both say it was read
            date = data.get(dated, "")
            con.execute("INSERT INTO reading_event (work_id, kind, date, rating, source) VALUES (?, ?, ?, ?, 'libib')",
                        (work, kind, date if DATE.fullmatch(date) else None,
                         _rating(data.get("rating", "")) if kind != "started" else None))
        con.execute("UPDATE libib_row SET work_id = ?, history_taken = 1 WHERE libib_id = ?", (work, row["libib_id"]))


def _rating(text: str) -> float | None:
    try:
        stars = float(text)
    except ValueError:
        return None
    return stars if 0.5 <= stars <= 5 and stars * 2 == int(stars * 2) else None
