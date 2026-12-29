"""The match list: titles that may be the same book, answered by a person in Excel (ADR-011).

It asks about two things: titles by one author that are almost the same, and copies of one title with different
numbers in a series. Answers are kept by author and title, so they survive a new scan, a moved file or a new pen name.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from . import names, reports
from .common.authors import split_authors
from .common.matcher import identify, near_matches
from .common.normalize import author_key, title_key

FILE = "matches.csv"
AUTHOR, TITLE, FOUND, OTHER, OTHER_FOUND, ANSWER = COLUMNS = (
    "Author", "Title", "Found as", "May be the same as", "Other found as", "Same book? (yes or no)")

Pair = tuple[str, str, str]  # author and two titles, in order. The same title twice: its copies have different numbers


def decisions(con: sqlite3.Connection, aliases: dict[str, str]) -> dict[Pair, bool]:
    """Every answer, under the preferred name of its author."""
    rows = con.execute("SELECT author_key, one_title, other_title, same_book FROM match_decision ORDER BY decided_at")
    return {(aliases.get(author, author), one, other): bool(same) for author, one, other, same in rows}


def apply_edits(con: sqlite3.Connection, path: Path) -> None:
    """Save the answers in the list. A cleared answer is forgotten. With an unclear one, nothing is saved."""
    if not path.exists():
        return
    aliases = names.author_aliases(con)
    answers = {_pair(row[AUTHOR], row[TITLE], row[OTHER], aliases):
               reports.yes_or_no(row[ANSWER], f"\"{row[TITLE]}\" in the match list")
               for row in reports.read_edited(path, COLUMNS)}
    known = decisions(con, aliases)
    with con:
        for (author, one, other), same in answers.items():
            if same == known.get((author, one, other)):
                continue
            for (stored,) in con.execute("SELECT author_key FROM match_decision WHERE (one_title, other_title) = (?, ?)",
                                         (one, other)).fetchall():
                if aliases.get(stored, stored) == author:
                    con.execute("DELETE FROM match_decision WHERE (author_key, one_title, other_title) = (?, ?, ?)",
                                (stored, one, other))
            if same is not None:
                con.execute("INSERT INTO match_decision (author_key, one_title, other_title, same_book)"
                            " VALUES (?, ?, ?, ?)", (author, one, other, same))


def update_list(con: sqlite3.Connection, path: Path, unsure: Iterable[list[sqlite3.Row]]) -> int:
    """Write the list, open questions first. `unsure` has the copies of each title whose numbers disagree.

    Returns how many questions are open.
    """
    aliases = names.author_aliases(con)
    decided = decisions(con, aliases)
    rows = {}
    for copies in unsure:
        author, title = split_authors(copies[0]["author"])[0], copies[0]["title"]
        first, *others = _found(copies)
        rows[_pair(author, title, title, aliases)] = {
            AUTHOR: author, TITLE: title, FOUND: first, OTHER: title, OTHER_FOUND: "; ".join(others)}
    for author, some, more in _similar(con, aliases):
        rows.setdefault(_pair(author, some[0]["title"], more[0]["title"], aliases), {
            AUTHOR: author, TITLE: some[0]["title"], FOUND: "; ".join(_found(some)),
            OTHER: more[0]["title"], OTHER_FOUND: "; ".join(_found(more))})
    for pair, row in rows.items():
        row[ANSWER] = {True: "yes", False: "no", None: ""}[decided.get(pair)]
    reports.write(path, COLUMNS, sorted(rows.values(), key=lambda row: (
        row[ANSWER] != "", row[AUTHOR].lower(), row[TITLE].lower(), row[OTHER].lower())))
    return sum(row[ANSWER] == "" for row in rows.values())


def _pair(author: str, title: str, other: str, aliases: dict[str, str]) -> Pair:
    one, two = sorted((title_key(title), title_key(other)))
    return aliases.get(author_key(author), author_key(author)), one, two


def _similar(con: sqlite3.Connection, aliases: dict[str, str]) -> Iterable[tuple[str, list[sqlite3.Row], list[sqlite3.Row]]]:
    """Author, copies of one title and copies of the other. Two books by the same pair of authors are listed once."""
    books, copies, author_names = [], defaultdict(list), {}
    for copy in con.execute("SELECT * FROM copy WHERE status = 'present' AND author IS NOT NULL ORDER BY id"):
        for name in split_authors(copy["author"]):
            book = identify(name, copy["title"], copy["series"], copy["series_number"], aliases)
            books.append(book)
            copies[book.key].append(copy)
            author_names.setdefault(book.key.author, name)
    seen = set()
    for match in near_matches(books):
        some, more = copies[match.one], copies[match.other]
        if (ids := (some[0]["id"], more[0]["id"])) not in seen:
            seen.add(ids)
            yield author_names[match.one.author], some, more


def _found(copies: list[sqlite3.Row]) -> list[str]:
    """What tells the copies apart, such as "Lantern #2 (Kindle)"."""
    found = []
    for copy in copies:
        number = "" if copy["series_number"] is None else f" #{copy['series_number']:g}"
        if copy["series_last_number"] is not None:
            number += f"-{copy['series_last_number']:g}"
        found.append(f"{copy['series'] or 'No series'}{number} ({copy['collection']})")
    return list(dict.fromkeys(found))
