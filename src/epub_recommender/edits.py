"""Correcting a book's details and ratings, and undoing that (UI-12).

What a correction means for the catalog is in catalog.py and series.py.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, NamedTuple

from . import catalog, corrections, descriptions, lookup, names, series
from .cards import SCORES
from .common.authors import last_first, split_authors
from .common.normalize import title_key
from .errors import AppError

LONGEST = {"title": 300, "authors": 300, "series": 300, "description": 5000}
MOVED = {"copy": "id", "reading_event": "id", "profile": "id", "feedback": "id", "event_log": "id", "libib_row": "libib_id"}
KEPT = ("list_item", "correction", "work_description", "number_suggestion", "different_book",
        "read_elsewhere")  # can belong to both books, so a copy is kept
Facts = dict[str, Any]


class Detail(NamedTuple):
    value: Any
    default: Any
    source: str | None  # of the default


class Saved(NamedTuple):
    change: int = 0  # to undo it. 0: nothing was different
    same_as: int = 0  # nothing is saved yet: this other book has the same title and author


def details(con: sqlite3.Connection, work: int) -> dict[str, Detail]:
    """Every detail and score that can be corrected. A score is only there if the AI described the book."""
    row = con.execute("SELECT w.*, s.name AS series FROM work w LEFT JOIN series s ON s.id = w.series_id WHERE w.id = ?",
                      (work,)).fetchone()
    authors = [name for (name,) in con.execute("""SELECT p.name FROM work_author a JOIN person p ON p.id = a.person_id
                                                  WHERE a.work_id = ? ORDER BY a.position""", (work,))]
    by = con.execute("SELECT author_source FROM copy WHERE work_id = ? AND author IS NOT NULL ORDER BY status <> 'present', id",
                     (work,)).fetchone()
    found = {"title": Detail(row["title"], row["title"], row["title_source"]),
             "authors": Detail(authors, authors, by[0] if by else row["title_source"]),
             "series": Detail(row["series"] or "", row["series"] or "", row["series_source"]),
             "number": Detail(row["series_number"], row["series_number"], row["series_number_source"])}
    text, source = descriptions.default(con, work)
    found["description"] = Detail(text, text, source)
    if profile := lookup.current_profiles(con, work).get(work):
        for scale in SCORES:
            given = profile.get("ai_scores", {}).get(scale, profile["scores"][scale]["value"])
            found[scale] = Detail(given, given, "ai")
    for field, change in corrections.of(con, work).items():
        if field in found:  # the default of a score or description isn't kept, because it's always at hand
            kept = field in (*corrections.NAMED, *corrections.PLACED)
            found[field] = (Detail(change["value"], change["base"], change["base_source"]) if kept
                            else found[field]._replace(value=change["value"]))
    return found


def in_words(names_: list[str]) -> str:
    return " and ".join(map(names.natural, names_))


def read(con: sqlite3.Connection, now: Mapping[str, Detail], sent: Mapping[str, str]) -> Facts:
    """What the reader typed, checked. A number that is left out isn't known."""
    for field, most in LONGEST.items():
        if len(sent[field]) > most:
            raise AppError(f"That {'name' if field == 'authors' else field} is too long. Use at most {most:,} characters.")
    new: Facts = {"title": " ".join(sent["title"].split()), "series": " ".join(sent["series"].split()),
                  "description": sent["description"].replace("\r\n", "\n").strip()}
    if not new["title"]:
        raise AppError("A book needs a title. Type one, or reset it to default.")
    typed = " ".join(sent["authors"].split())
    new["authors"] = now["authors"].value if typed == in_words(now["authors"].value) else [
        known_name(con, name) for name in split_authors(typed)]
    if not new["authors"] and now["authors"].value:
        raise AppError("Type the author, or reset it to default.")
    number = read_number(sent["number"])
    new["number"] = number if new["series"] else None
    for scale in SCORES:
        if scale in now:
            if sent[scale] not in ("0", "1", "2", "3"):
                raise AppError("Each rating must be from 0 to 3.")
            new[scale] = int(sent[scale])
    return new


def read_number(text: str) -> float | None:
    """A typed place in a series."""
    text = text.strip().replace(",", ".")
    if text and not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,2})?", text):
        raise AppError("The number in the series must be like 3 or 2.5.")
    return float(text) if text else None


def known_name(con: sqlite3.Connection, name: str) -> str:
    """The name as the app has it, if this is someone it knows. Else "Last, First", also if it was typed the other way."""
    person = names.find_person(con, name)
    return (con.execute("SELECT name FROM person WHERE id = ?", (person,)).fetchone()[0] if person
            else name if "," in name else last_first(name))


def save(con: sqlite3.Connection, work: int, sent: Mapping[str, str], same: bool | None = None) -> Saved:
    """`sent` has every field of the form as text. `same` is the answer when another book has the new title and author."""
    now = details(con, work)
    new = read(con, now, sent)
    changed = {field: value for field, value in new.items() if value != now[field].value}
    start = _new_start(con, work, sent["start"]) if "series" not in changed else None
    if not changed and start is None:
        return Saved()
    twin = _twin(con, work, new) if changed.keys() & {*corrections.NAMED} else 0
    if twin and same is None:
        return Saved(same_as=twin)
    if "series" in changed:  # the number on the page belongs with it, also if that stays the same
        changed.setdefault("number", new["number"])
    return Saved(_change(con, work, changed, start, twin, bool(same)))


def undo_detail(con: sqlite3.Connection, work: int, field: str) -> int:
    """Back to how it was before the reader corrected it. If the files were renamed since, that is a correction of its own."""
    change = corrections.of(con, work).get(field)
    if change is None:
        raise AppError("That was already undone.")
    return _change(con, work, {field: change["was"]}, None, 0, False)


def _change(con: sqlite3.Connection, work: int, changed: Facts, start: tuple[int, int | None, int | None] | None, twin: int,
            same: bool) -> int:
    now, before = details(con, work), corrections.of(con, work)
    today = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    after = dict(before)
    for field, value in changed.items():
        was = before[field]["was"] if field in before else now[field].value
        after[field] = {"value": value, "was": was, "base": now[field].default, "base_source": now[field].source, "changed_at": today}
    for field, row in sorted(after.items(), key=lambda item: item[0] == "number"):  # last, because it depends on the series
        together = field == "number" and after.get("series", {}).get("value")
        if (row["value"] == row["was"] == row["base"] and not together
                or field == "number" and "series" in after and not after["series"]["value"]):
            del after[field]
    with con:
        merged = None
        if twin and same:  # what the reader corrected in the other book counts, unless this one has its own
            after = {field: row for field, row in corrections.of(con, twin).items()
                     if field not in (*corrections.NAMED, *corrections.PLACED)} | after
            merged = _take_in(con, twin, work)
        if twin and not same:
            con.execute("INSERT OR IGNORE INTO different_book VALUES (?, ?)", sorted((work, twin)))
        _replace(con, work, after)
        if start:
            con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (start[2], start[0]))
        detail = {"corrections": [before, after], "start": start, "apart": twin if twin and not same else 0, "merged": merged}
        number = con.execute("INSERT INTO event_log (kind, work_id, detail) VALUES ('edited', ?, ?)", (work, json.dumps(detail))).lastrowid
    _work_out(con, work, changed, merged is not None)
    assert number is not None
    return number


def take_back(con: sqlite3.Connection, number: int) -> None:
    """Puts everything back as before a change. Refused if it changed again since."""
    row = con.execute("SELECT work_id, detail FROM event_log WHERE id = ? AND kind = 'edited'", (number,)).fetchone()
    if row is None or row["work_id"] is None:
        raise AppError("There's nothing to undo there.")
    work, detail = row["work_id"], json.loads(row["detail"])
    before, after = detail["corrections"]
    start, merged = detail["start"], detail["merged"]
    if con.execute("""SELECT 1 FROM renamed_file r JOIN event_log e ON e.id = r.event_id WHERE e.work_id = ? AND e.id > ? AND r.done
                      AND NOT EXISTS (SELECT 1 FROM renamed_file back WHERE back.undoes_id = r.id AND back.done)""",
                   (work, number)).fetchone():
        raise AppError("The files were renamed after that. Undo the details one by one on the page “Your changes”.")
    if _values(corrections.of(con, work)) != _values(after) or start and _start_of(con, start[0]) != start[2]:
        raise AppError("That can't be undone any more, because the book was changed again.")
    try:
        with con:
            if merged:
                _let_go(con, merged, work)
            if detail["apart"]:
                con.execute("DELETE FROM different_book WHERE (one_id, other_id) = (?, ?)", sorted((work, detail["apart"])))
            _replace(con, work, before)
            if start:
                con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (start[1], start[0]))
            con.execute("DELETE FROM event_log WHERE id = ?", (number,))
    except sqlite3.IntegrityError:
        raise AppError("That can't be undone any more, because one of the two books was changed again.") from None
    _work_out(con, work, {*before, *after}, bool(merged))


def _values(rows: Mapping[str, Facts]) -> Facts:
    return {field: row["value"] for field, row in rows.items()}


def _work_out(con: sqlite3.Connection, work: int, fields: Any, merged: bool) -> None:
    """The same as a scan does after reading the files, so an edit and the next scan always agree."""
    if not merged and not {*fields} & {*corrections.NAMED, *corrections.PLACED}:
        return
    work_out(con, work)


def work_out(con: sqlite3.Connection, work: int) -> None:
    """Brings the whole catalog in line with the copies and the corrections, after something about this book changed."""
    before = _series_of(con, work)
    catalog.update_works(con)
    series.place_works(con)
    with con:  # an author who has no book left in the series isn't one of its authors any more
        for number in {before, _series_of(con, work)} - {None}:
            con.execute("""DELETE FROM series_person WHERE series_id = ?1 AND NOT EXISTS (SELECT 1 FROM series WHERE parent_id = ?1)
                           AND EXISTS (SELECT 1 FROM work WHERE series_id = ?1)
                           AND person_id NOT IN (SELECT a.person_id FROM work_author a JOIN work w ON w.id = a.work_id
                                                 WHERE w.series_id = ?1)""", (number,))


def _series_of(con: sqlite3.Connection, work: int) -> int | None:
    return con.execute("SELECT series_id FROM work WHERE id = ?", (work,)).fetchone()[0]


def _replace(con: sqlite3.Connection, work: int, rows: Mapping[str, Facts]) -> None:
    """The corrections of a book, and its title and authors: a book without files isn't worked out again."""
    title, authors = (details(con, work)[field] for field in corrections.NAMED)
    corrections.replace(con, work, dict(rows))
    catalog.set_names(con, work, rows["title"]["value"] if "title" in rows else title.default,
                      "manual" if "title" in rows else title.source,
                      rows["authors"]["value"] if "authors" in rows else authors.default)


# ---- Which book a series starts with

def _start_of(con: sqlite3.Connection, number: int) -> int | None:
    row = con.execute("SELECT entry_work_id FROM series WHERE id = ?", (number,)).fetchone()
    return row[0] if row else None


def _new_start(con: sqlite3.Connection, work: int, sent: str) -> tuple[int, int | None, int | None] | None:
    """The series with its start before and after, if that is different."""
    number = _series_of(con, work)
    if number is None or not sent:
        return None
    if not re.fullmatch(r"\d{1,18}", sent) or int(sent) and con.execute(
            "SELECT 1 FROM work WHERE id = ? AND series_id = ?", (int(sent), number)).fetchone() is None:
        raise AppError("Choose a book from the list to start the series with.")
    before, after = _start_of(con, number), int(sent) or None
    return (number, before, after) if before != after else None


# ---- Two books that turn out to be one

def _twin(con: sqlite3.Connection, work: int, new: Facts) -> int:
    """Another book with this title and one of these authors, unless the reader keeps the two apart. 0 if there is none."""
    people = [person for name in new["authors"] if (person := names.find_person(con, name))]
    row = con.execute("""SELECT w.id FROM work w JOIN work_author a ON a.work_id = w.id WHERE w.title_key = ? AND w.id <> ?
                         AND a.person_id IN (SELECT value FROM json_each(?)) ORDER BY w.id""",
                      (title_key(new["title"]), work, json.dumps(people))).fetchall()
    return next((other for (other,) in row if other not in corrections.apart(con).get(work, set())), 0)


def _of_both(table: str) -> str:
    return "one_id IN (?1, ?2) OR other_id IN (?1, ?2)" if table == "different_book" else "work_id IN (?1, ?2)"


def _take_in(con: sqlite3.Connection, other: int, work: int) -> Facts:
    """`other` becomes part of `work`. Returns all that is needed to take them apart again."""
    kept = {"work": dict(con.execute("SELECT * FROM work WHERE id = ?", (other,)).fetchone()),
            "moved": {table: [row[0] for row in con.execute(f"SELECT {key} FROM {table} WHERE work_id = ?", (other,))]
                      for table, key in MOVED.items()},
            "authors": [dict(row) for row in con.execute("SELECT * FROM work_author WHERE work_id = ?", (other,))],
            "starts": [row[0] for row in con.execute("SELECT id FROM series WHERE entry_work_id = ?", (other,))],
            "kept": {table: [dict(row) for row in con.execute(f"SELECT * FROM {table} WHERE {_of_both(table)}", (other, work))]
                     for table in KEPT}}
    catalog.merge_works(con, other, work)
    return kept


def _let_go(con: sqlite3.Connection, kept: Facts, work: int) -> None:
    other = kept["work"]["id"]
    insert(con, "work", kept["work"])
    for table, key in MOVED.items():
        con.executemany(f"UPDATE {table} SET work_id = ? WHERE {key} = ? AND work_id = ?",
                        [(other, row, work) for row in kept["moved"][table]])
    for row in kept["authors"]:
        insert(con, "work_author", row)
    con.executemany("UPDATE series SET entry_work_id = ? WHERE id = ?", [(other, number) for number in kept["starts"]])
    for table, rows in kept["kept"].items():
        con.execute(f"DELETE FROM {table} WHERE {_of_both(table)}", (other, work))
        for row in rows:
            insert(con, table, row)


def insert(con: sqlite3.Connection, table: str, row: Facts) -> None:
    con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))


# ---- Everything the reader changed

def changes(con: sqlite3.Connection) -> list[Facts]:
    """Every corrected detail that differs from what it was, by title."""
    rows = con.execute("SELECT c.work_id, c.field, c.value, c.was, w.title FROM correction c JOIN work w ON w.id = c.work_id"
                       " WHERE c.value <> c.was ORDER BY w.title COLLATE NOCASE, w.id, c.field").fetchall()
    return [{"id": row["work_id"], "title": row["title"], "field": row["field"], "name": NAMES[row["field"]],
             "was": shown(row["field"], json.loads(row["was"])), "now": shown(row["field"], json.loads(row["value"]))} for row in rows]


def starts(con: sqlite3.Connection) -> list[Facts]:
    """Every series that the reader starts with a book of their choice."""
    return [dict(row) for row in con.execute("SELECT s.id, s.name, w.title FROM series s JOIN work w ON w.id = s.entry_work_id"
                                             " ORDER BY s.name COLLATE NOCASE")]


def any_order(con: sqlite3.Connection) -> list[Facts]:
    """Every series that the reader can read in any order."""
    return [dict(row) for row in con.execute("SELECT id, name FROM series WHERE any_order ORDER BY name COLLATE NOCASE")]


NAMES = {"title": "Title", "authors": "Author", "series": "Series", "number": "Number in the series", "description": "Description"} | SCORES


def shown(field: str, value: Any) -> str:
    if field == "authors":
        return in_words(value) or "unknown"
    if field == "number":
        return "not sure" if value is None else f"{value:g}"
    if field in SCORES:
        return f"{value} of 3"
    return (value[:80].rstrip() + "…" if len(value) > 80 else value) or "none"
