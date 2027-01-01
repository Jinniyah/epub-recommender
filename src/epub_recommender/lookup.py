"""Finds a book, an author or a series and gathers everything the app knows about it. Reads only, asks no AI (LKP-1)."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, NamedTuple

from . import corrections, history, profiles
from .common.normalize import author_key, series_key, title_key
from .names import AUTHORS

Facts = dict[str, Any]
STATUS = {"unread": "not read", "reading": "reading", "read": "read", "didnt_finish": "life is too short"}
EVENT = {"started": "started", "finished": "finished", "didnt_finish": "life is too short"}
UNKNOWN = "#ZZ"  # in the series, place unknown
POSSESSIVE = re.compile(r"['‘’‛ʼ`´]s\b", re.IGNORECASE)


@dataclass(frozen=True)
class Hit:
    id: int
    name: str


# ---- Finding

def find_books(con: sqlite3.Connection, text: str) -> list[Hit]:
    """By title, also one that only a copy has, such as a subtitle."""
    keys = defaultdict(set)
    for work, title in con.execute("SELECT id, title FROM work UNION SELECT work_id, title FROM copy"
                                   " WHERE work_id IS NOT NULL AND title IS NOT NULL"):
        keys[work].add((title_key(title), title_key(_bare(title))))
    names = {row["id"]: row["title"] + (f", by {row['authors']}" if row["authors"] else "")
             for row in con.execute(f"SELECT w.id, w.title, {AUTHORS} AS authors FROM work w")}
    return _matching(title_key(text), keys, names)


def find_authors(con: sqlite3.Connection, text: str) -> list[Hit]:
    """By any of their names, pen names included."""
    keys = defaultdict(set)
    for person, key, name in con.execute("SELECT person_id, key, name FROM person_alias"):
        keys[person].add((key, author_key(_bare(name))))
    return _matching(author_key(text), keys, dict(con.execute("SELECT id, name FROM person").fetchall()))


def find_series(con: sqlite3.Connection, text: str) -> list[Hit]:
    keys = defaultdict(set)
    for series, key, name in con.execute("SELECT series_id, key, name FROM series_alias"):
        keys[series].add((key, series_key(_bare(name))))
    names = {number: name + (f", by {people}" if people else "") for number, name, people in con.execute("""
        SELECT s.id, s.name, (SELECT group_concat(p.name, '; ') FROM series_person sp JOIN person p ON p.id = sp.person_id
                              WHERE sp.series_id = s.id) FROM series s""")}
    return _matching(series_key(text), keys, names)


def _bare(name: str) -> str:
    """"The Smuggler's Lamp" as "The Smuggler Lamp", so it is found by both words: a key only has "smugglers"."""
    return POSSESSIVE.sub("", name)


def _matching(wanted: str, keys: Mapping[int, Iterable[tuple[str, str]]], names: Mapping[int, str]) -> list[Hit]:
    """Everything with all the wanted words in one of its names. A name that is exactly that comes first.

    Each name has two keys: as it is, and without any "'s".
    """
    words = set(wanted.split())
    if not words:
        return []
    hits = [number for number, known in keys.items() if any(words <= {*key.split(), *bare.split()} for key, bare in known)]
    return [Hit(number, names[number])
            for number in sorted(hits, key=lambda number: (all(wanted != key for key, _without in keys[number]),
                                                           names[number].casefold(), number))]


# ---- Gathering

def book(con: sqlite3.Connection, work: int) -> Facts:
    [facts] = _books(con, "w.id = ?", work)
    row = con.execute("SELECT work_type, order_code, order_number, series_id FROM work WHERE id = ?", (work,)).fetchone()
    facts["owned_of_series"] = owned_of_series(con, row["series_id"]) if row["series_id"] else None
    facts["reading_order"] = f"{row['order_code'] or ''}{row['order_number']:g}" if row["order_number"] is not None else None
    facts["work_type"] = row["work_type"]
    facts["copies"] = [dict(copy) for copy in con.execute("""
        SELECT id, medium, format, collection, source_label, path, libib_id, version_kind, status, narrator, minutes, condition
        FROM copy WHERE work_id = ? ORDER BY status <> 'present', medium, id""", (work,))]
    facts["found_in"] = [dict(copy) for copy in con.execute("""
        SELECT c.id, c.title, c.path, c.status FROM omnibus_work o JOIN copy c ON c.id = o.copy_id
        WHERE o.work_id = ? AND c.work_id IS NOT o.work_id ORDER BY c.id""", (work,))]
    facts["profile"] = current_profiles(con, work).get(work)
    facts["reading"] = asdict(history.readings(con).get(work, history.Reading()))
    facts["reading_events"] = [dict(event) for event in con.execute(
        "SELECT kind, date, rating, reason, source FROM reading_event WHERE work_id = ? ORDER BY id", (work,))]
    return facts


def author(con: sqlite3.Connection, person: int) -> Facts:
    name = con.execute("SELECT name FROM person WHERE id = ?", (person,)).fetchone()[0]
    aliases = con.execute("SELECT name FROM person_alias WHERE person_id = ? ORDER BY name", (person,))
    books = _books(con, "w.id IN (SELECT work_id FROM work_author WHERE person_id = ?)", person)
    groups: dict[tuple[int | None, str | None], list[Facts]] = defaultdict(list)
    for item in sorted(books, key=lambda item: (item["series"] is None, (item["series"] or "").casefold())):
        groups[item["series_id"], item["series"]].append(item)
    return {"id": person, "name": name, "other_names": [alias for (alias,) in aliases if alias != name],
            "series": [{"id": number, "name": series, "books": items} for (number, series), items in groups.items()]}


def series(con: sqlite3.Connection, number: int) -> Facts:
    row = con.execute("""SELECT s.name, s.any_order, p.name AS part_of, w.title AS start
                         FROM series s LEFT JOIN series p ON p.id = s.parent_id
                         LEFT JOIN work w ON w.id = s.entry_work_id WHERE s.id = ?""", (number,)).fetchone()
    aliases = con.execute("SELECT name FROM series_alias WHERE series_id = ? ORDER BY name", (number,))
    parts = con.execute("SELECT name FROM series WHERE parent_id = ? ORDER BY name", (number,))
    return {"id": number, "name": row["name"], "other_names": [alias for (alias,) in aliases if alias != row["name"]],
            "part_of": row["part_of"], "contains": [name for (name,) in parts],
            "any_order": bool(row["any_order"]), "start": row["start"] or _first(con, number),
            "owned_of_series": owned_of_series(con, number), "books": in_series(con, number)}


def in_series(con: sqlite3.Connection, number: int) -> list[Facts]:
    return _books(con, "w.series_id = ?", number)


def with_parts(con: sqlite3.Connection, number: int) -> list[Facts]:
    """The books of this series, and then of every series that is a part of it."""
    found = con.execute("""WITH RECURSIVE part(id, name, any_order, depth) AS (
                               SELECT id, name, any_order, 0 FROM series WHERE id = ?
                               UNION SELECT s.id, s.name, s.any_order, depth + 1
                               FROM series s JOIN part ON s.parent_id = part.id WHERE depth < 9)
                           SELECT id, name, any_order FROM part GROUP BY id ORDER BY min(depth), name""", (number,)).fetchall()
    return [{"id": series_id, "name": name, "any_order": bool(any_order), "books": in_series(con, series_id)}
            for series_id, name, any_order in found]


def _first(con: sqlite3.Connection, series_id: int) -> str | None:
    """The lowest-numbered book. A collection or anthology is never the start (ADR-004)."""
    row = con.execute("""SELECT title FROM work WHERE series_id = ? AND series_number IS NOT NULL
                         AND coalesce(work_type, 'novel') = 'novel' ORDER BY series_number, id LIMIT 1""",
                      (series_id,)).fetchone()
    return row[0] if row else None


def owned_of_series(con: sqlite3.Connection, series_id: int) -> str:
    """Which books of a series are in the library right now, such as "You own #1 to #3 and #5 of this series." """
    books = con.execute("""SELECT w.series_number, max(c.series_last_number) FROM work w
                           JOIN copy c ON c.work_id = w.id AND c.status = 'present'
                           WHERE w.series_id = ? GROUP BY w.id""", (series_id,)).fetchall()
    owned = places(books)
    unknown = sum(first is None for first, _last in books)
    if not books:
        return "You don't own any book of this series."
    if len(books) == 1 and len(owned) <= 1:
        return "This is the only book you own in this series."
    if not owned:
        return f"You own {unknown} books of this series, with unknown position."
    return f"You own {spans(owned)} of this series" + (f", plus {unknown} with unknown position." if unknown else ".")


def places(books: Iterable[tuple[float | None, float | None]]) -> set[float]:
    """The numbers these books have in a series, each given as its first and its last number."""
    found: set[float] = set()
    for first, last in books:
        if first is not None:  # an omnibus also has every whole number up to its last one
            found |= {first, *range(math.ceil(first), math.floor(last or first) + 1)}
    return found


def spans(places: Iterable[float]) -> str:
    """Three or more whole numbers in a row become one span. A number such as #1.5 stands on its own."""
    runs: list[list[float]] = []
    for place in sorted(places, key=lambda place: (place % 1 != 0, place)):
        if runs and place % 1 == 0 and place == runs[-1][-1] + 1:
            runs[-1].append(place)
        else:
            runs.append([place])
    parts = []
    for run in sorted(runs):
        parts += [f"#{run[0]:g} to #{run[-1]:g}"] if len(run) > 2 else [f"#{place:g}" for place in run]
    return " and ".join(part for part in (", ".join(parts[:-1]), parts[-1]) if part)


def books(con: sqlite3.Connection, works: Sequence[int]) -> list[Facts]:
    """Short facts of these books, in this order."""
    found = {item["id"]: item for item in _books(con, "w.id IN (SELECT value FROM json_each(?))", json.dumps(works))}
    return [found[work] for work in works]


def _books(con: sqlite3.Connection, which: str, value: int | str) -> list[Facts]:
    """In series order, the ones with an unknown place last. `which` is always one of the fixed texts above."""
    read = history.readings(con)
    rows = con.execute(f"""
        SELECT w.id, w.title, {AUTHORS} AS authors, w.series_id, s.name AS series, w.series_number,
               EXISTS (SELECT 1 FROM copy WHERE work_id = w.id AND status = 'present') AS owned
        FROM work w LEFT JOIN series s ON s.id = w.series_id WHERE {which}
        ORDER BY w.series_number IS NULL, w.series_number, w.order_number, w.title COLLATE NOCASE, w.id""", (value,))
    return [dict(row) | {"owned": bool(row["owned"]), "status": read.get(row["id"], history.Reading()).status} for row in rows]


def current_profiles(con: sqlite3.Connection, work: int | None = None) -> dict[int, Facts]:
    """The newest profile of each work, or of one. One from an older question may lack fields, so it doesn't count.

    With the reader's own scores, so everything that shows or uses a score has the right one.
    """
    rows = con.execute("SELECT * FROM profile WHERE prompt_version = ? AND (? IS NULL OR work_id = ?) ORDER BY id",
                       (profiles.VERSION, work, work))
    found = {row["work_id"]: json.loads(row["data"]) | {
        "model": row["model"], "prompt_version": row["prompt_version"], "created_at": row["created_at"]} for row in rows}
    for number, changes in corrections.by_work(con).items():
        if number in found:
            profiles.correct(found[number], {scale: level for scale, level in changes.items() if scale in profiles.SCALES})
    return found


def described_before_change(con: sqlite3.Connection, work: int) -> bool:
    """Whether the reader changed the description after the AI described this book."""
    return con.execute("""SELECT 1 FROM correction c WHERE work_id = ? AND field = 'description' AND changed_at >
                          (SELECT max(created_at) FROM profile WHERE work_id = c.work_id AND prompt_version = ?)""",
                       (work, profiles.VERSION)).fetchone() is not None


def with_pairing(con: sqlite3.Connection, pairing: str) -> list[Facts]:
    """Every owned book with this romance pairing, main or side plot, and its present copies."""
    copies = defaultdict(list)
    for copy in con.execute("SELECT work_id, medium, format, collection, path, libib_id FROM copy"
                            " WHERE status = 'present' AND work_id IS NOT NULL ORDER BY id"):
        copies[copy["work_id"]].append({name: copy[name] for name in copy.keys() if name != "work_id"})  # noqa: SIM118
    wanted = {work: profile for work, profile in current_profiles(con).items()
              if work in copies and pairing in profiles.pairings(profile)}
    books = con.execute(f"SELECT w.id, w.title, {AUTHORS} AS authors FROM work w ORDER BY authors COLLATE NOCASE, w.title COLLATE NOCASE")
    return [dict(row) | {"pairing": profiles.pairing_label(wanted[row["id"]]), "copies": copies[row["id"]]}
            for row in books if row["id"] in wanted]


def without_profile(con: sqlite3.Connection) -> int:
    return con.execute("SELECT count(DISTINCT work_id) FROM copy WHERE status = 'present' AND work_id NOT IN"
                       " (SELECT work_id FROM profile WHERE prompt_version = ?)", (profiles.VERSION,)).fetchone()[0]


# ---- Showing as plain text

def book_lines(facts: Facts) -> list[str]:
    place = f" {_place(facts)}" if facts["series"] else ""
    lines = [facts["title"], f"Author: {facts['authors'] or 'unknown'}", f"Series: {facts['series'] or 'none'}{place}"]
    if facts["owned_of_series"]:
        lines.append(facts["owned_of_series"])
    if facts["reading_order"]:
        lines.append(f"Reading order: {facts['reading_order']}")
    lines += [f"Type: {facts['work_type'] or 'not known yet'}", f"Reading: {_reading(facts)}"]
    lines += [f"  {EVENT[event['kind']]} {event['date'] or '(date unknown)'}, from {event['source']}"
              + (f": {event['reason']}" if event["reason"] else "") for event in facts["reading_events"]]
    lines += ["", f"Copies: {len(facts['copies'])}"]
    for copy in facts["copies"]:
        about = [copy["medium"], copy["format"], copy["version_kind"], copy["collection"], copy["status"], copy["condition"],
                 copy["narrator"] and f"read by {copy['narrator']}", copy["minutes"] and f"{copy['minutes']} minutes"]
        lines += [f"  {', '.join(part for part in about if part)}", f"    {copy['path'] or 'Libib ' + copy['libib_id']}"]
    lines += [f"  also in: {copy['path'] or copy['title']} ({copy['status']})" for copy in facts["found_in"]]
    return [*lines, "", *_profile_lines(facts["profile"])]


def _profile_lines(profile: Facts | None) -> list[str]:
    if profile is None:
        return ["Profile: none yet"]
    rating = profiles.content_rating(profile)
    many = {"Tone": "tone", "Style": "style", "Humor": "humor_style", "Content warnings": "content_warnings"}
    made = f"made {profile['created_at'][:10]} by {profile['model']}, question {profile['prompt_version']}"
    lines = [f"Profile: {made}, confidence {profile['confidence']:g}",
             f"  {profile['hook']}",
             f"  Genre: {', '.join([profile['genre_primary'], *profile['genre_secondary']])}",
             f"  For: {profile['audience']}. Length: {profile['length']}. Ending: {profile['ending']}.",
             f"  Rating: {rating.label}" + (f" ({', '.join(rating.because)})" if rating.because else "")]
    lines += [f"  {label}: {', '.join(profile[field]) or 'none'}" for label, field in many.items()]
    for scale, score in profile["scores"].items():
        pairing = f", {profiles.pairing_label(profile)}" if scale == "romance" and score["value"] else ""
        lines.append(f"  {profiles.level_text(scale, score['value'])} ({score['value']} of 3){pairing}")
    if profile["changes_over_time"]:
        lines.append(f"  Later: {profile['changes_over_time']}")
    return lines + (["  Marked as not something to recommend"] if profile["dont_recommend"] else [])


def author_lines(facts: Facts) -> list[str]:
    lines = [facts["name"], *_other_names(facts)]
    for group in facts["series"]:
        lines += ["", group["name"] or "Not in a series", *_list(group["books"], numbered=group["name"] is not None)]
    return lines


def series_lines(facts: Facts) -> list[str]:
    lines = [facts["name"], *_other_names(facts)]
    if facts["part_of"]:
        lines.append(f"Part of: {facts['part_of']}")
    if facts["contains"]:
        lines.append(f"Contains: {'; '.join(facts['contains'])}")
    lines.append("Can be read in any order" if facts["any_order"] else f"Start with: {facts['start'] or 'not known yet'}")
    if unplaced := sum(item["series_number"] is None for item in facts["books"]):
        lines.append(f"Place unknown ({UNKNOWN}): {unplaced}")
    return [*lines, facts["owned_of_series"], "", *_list(facts["books"], numbered=True)]


def _other_names(facts: Facts) -> list[str]:
    return [f"Also: {'; '.join(facts['other_names'])}"] if facts["other_names"] else []


def _list(books: Iterable[Facts], numbered: bool) -> list[str]:
    return [f"  {_place(item) + ' ' if numbered else ''}{item['title']}: {STATUS[item['status']]}"
            + ("" if item["owned"] else ", not owned") for item in books]


def _place(item: Facts) -> str:
    return UNKNOWN if item["series_number"] is None else f"#{item['series_number']:g}"


def _reading(facts: Facts) -> str:
    reading = facts["reading"]
    return STATUS[reading["status"]] + (f", {reading['rating']:g} of 5 stars" if reading["rating"] else "")


def pairing_lines(books: Iterable[Facts]) -> list[str]:
    return [line for item in books for line in (
        f"{item['title']}, by {item['authors'] or 'unknown'}: {item['pairing']}",
        *(f"    {copy['path'] or _shelf(copy)}" for copy in item["copies"]))]


PAIRING_FILE = "romance_pairing.csv"
PAIRING_COLUMNS = ("Title", "Author", "Romance pairing", "Format", "Collection", "Path")


def pairing_rows(books: Iterable[Facts]) -> list[dict[str, str]]:
    """One row for each copy."""
    return [dict(zip(PAIRING_COLUMNS, (item["title"], item["authors"] or "", item["pairing"], copy["format"] or copy["medium"],
                                       copy["collection"], copy["path"] or _shelf(copy)), strict=True))
            for item in books for copy in item["copies"]]


def _shelf(copy: Facts) -> str:
    return f"{copy['medium']}, Libib {copy['libib_id']}"


class Kind(NamedTuple):
    find: Callable[[sqlite3.Connection, str], list[Hit]]
    gather: Callable[[sqlite3.Connection, int], Facts]
    lines: Callable[[Facts], list[str]]


KINDS = {"book": Kind(find_books, book, book_lines), "author": Kind(find_authors, author, author_lines),
         "series": Kind(find_series, series, series_lines)}
