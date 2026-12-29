"""The author list: filled from the books, and checked by a person in Excel (FR132, ADR-004).

Spellings that differ only in order, dots, accents or capitals are one name already. Anything less certain is
only a suggestion: names are never joined without a yes.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from rapidfuzz import fuzz

from . import names, reports
from .common.authors import split_authors
from .common.normalize import author_key
from .errors import AppError

NAME, PREFERRED, BOOKS, EXAMPLE, SUGGESTION, ANSWER = COLUMNS = (
    "Name", "Preferred name", "Books", "Example", "May be the same as", "Same person? (yes or no)")
ANSWERS = {"": None, "yes": True, "y": True, "no": False, "n": False}
SIMILAR = 88


def apply_edits(con: sqlite3.Connection, path: Path) -> None:
    """Save what was changed in the list since it was written. All of it or, with an unclear answer, nothing."""
    if not path.exists():
        return
    rows = reports.read_edited(path, COLUMNS)
    before = {row["key"]: row["preferred"] for row in _aliases(con)}
    with con:
        for row in rows:
            if (key := author_key(row[NAME])) in before:
                _apply(con, row, key, before[key])


def update_list(con: sqlite3.Connection, path: Path) -> int:
    """Add the authors of new books and write the list, look-alikes first. Returns how many need an answer."""
    books = _books_by_name(con)
    with con:
        for titles in books.values():
            if names.find_person(con, titles.name) is None:
                names.add_person(con, titles.name)
    aliases = _aliases(con)
    alone = {person for person, count in Counter(row["person_id"] for row in aliases).items() if count == 1}
    suggested = _look_alikes(con, books)
    rows = []
    for row in aliases:
        titles = books.get(row["key"])
        if not titles and row["person_id"] in alone:
            continue  # the books were renamed or removed since
        rows.append({NAME: row["name"], PREFERRED: row["preferred"], BOOKS: titles.count if titles else 0,
                     EXAMPLE: titles.example if titles else "", SUGGESTION: suggested.get(row["key"], "")})
    rows.sort(key=lambda row: (not row[SUGGESTION], row[PREFERRED].lower(), row[NAME].lower()))
    reports.write(path, COLUMNS, rows)
    return len(suggested)


class _Titles:
    """The books under one name, however it's spelled."""

    def __init__(self) -> None:
        self.spellings: Counter[str] = Counter()
        self.example = ""

    @property
    def count(self) -> int:
        return self.spellings.total()

    @property
    def name(self) -> str:
        """The most used spelling. In a tie, one with a comma and capitals."""
        return max(self.spellings, key=lambda name: (self.spellings[name], "," in name, name != name.lower(), name))


def _books_by_name(con: sqlite3.Connection) -> dict[str, _Titles]:
    books: dict[str, _Titles] = defaultdict(_Titles)
    for author, title in con.execute("SELECT author, title FROM copy WHERE author IS NOT NULL ORDER BY title"):
        for name in split_authors(author):
            titles = books[author_key(name)]
            titles.spellings[name] += 1
            titles.example = titles.example or title
    return dict(books)


def _aliases(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("SELECT a.key, a.name, a.person_id, p.name AS preferred FROM person_alias a"
                       " JOIN person p ON p.id = a.person_id").fetchall()


def _look_alikes(con: sqlite3.Connection, books: dict[str, _Titles]) -> dict[str, str]:
    """For the key of a name, the best similar one: a likely typo, or the same name with more parts to it."""
    people = {author_key(row["preferred"]): row["preferred"] for row in _aliases(con)}
    owner = {row["key"]: author_key(row["preferred"]) for row in _aliases(con)}
    different = {frozenset((owner.get(one), owner.get(other)))
                 for one, other in con.execute("SELECT one_key, other_key FROM different_people")}
    count = Counter()
    for key, titles in books.items():
        count[owner[key]] += titles.count
    found: dict[str, tuple[float, str]] = {}
    for one, other in combinations(sorted(key for key in people if count[key]), 2):
        words, more = set(one.split()), set(other.split())
        extended = min(len(words), len(more)) > 1 and (words < more or more < words)
        score = max(fuzz.ratio(one, other), SIMILAR if extended else 0)
        if score >= SIMILAR and frozenset((one, other)) not in different:
            rare, common = sorted((one, other), key=lambda key: count[key])
            found[rare] = max(found.get(rare, (0, "")), (score, people[common]))
    return {key: name for key, (_score, name) in found.items()}


def _apply(con: sqlite3.Connection, row: dict[str, str], key: str, preferred_before: str) -> None:
    name, preferred, suggestion = row[NAME], row[PREFERRED].strip(), row[SUGGESTION].strip()
    answer = row[ANSWER].strip().lower()
    if answer not in ANSWERS:
        raise AppError(f"In the author list, the answer for \"{name}\" must be yes or no, not \"{row[ANSWER]}\".")
    person = names.find_person(con, name)
    if ANSWERS[answer] is False:
        other = suggestion or preferred_before
        if author_key(other) != key:
            con.execute("INSERT OR IGNORE INTO different_people VALUES (?, ?)", sorted((key, author_key(other))))
            if not suggestion and names.find_person(con, other) == person:
                names.separate(con, name)
    elif ANSWERS[answer] and suggestion:
        names.merge_people(con, person, names.add_person(con, suggestion))
    elif preferred and preferred != preferred_before:
        if "?" in preferred:
            raise AppError("The author list was saved in a way that loses some letters. "
                           "In Excel, use Save As and choose \"CSV UTF-8\".")
        owner = names.find_person(con, preferred)
        if owner not in (None, person):
            names.merge_people(con, person, owner)
        else:
            names.rename_person(con, person, preferred)
