"""Turns ranked books into the picks to show: the right book of each series, some variety, and which copy (REC-6).

The rank stays as it is. A book is only passed over, and the next best takes its place.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from typing import NamedTuple

from . import history
from .filters import MEDIUM, SHORT_STORIES
from .ranking import Pick
from .wishes import NOT_SAID, Wishes

PICKS = 6
PER_AUTHOR = 2
FIRST = 1  # a series that wasn't started can't start later than this. A prequel, such as #0.5, comes before it
MEDIA = ("ebook", "audiobook", "physical")


class Book(NamedTuple):
    id: int
    series: int | None
    number: float | None
    last_number: float | None  # of an omnibus
    work_type: str | None


def in_reading_order(con: sqlite3.Connection, ranked: Sequence[Pick], wishes: Wishes, loved: Collection[int] = ()) -> list[Pick]:
    """Without the books that aren't the next one to read in their series. `loved` books count as read."""
    if wishes["short_stories"]:  # a collection is never the start of a series, but here it's what was asked for
        return list(ranked)
    books = [Book(*row) for row in con.execute("""
        SELECT w.id, w.series_id, w.series_number,
               (SELECT max(series_last_number) FROM copy WHERE work_id = w.id AND status = 'present'), w.work_type
        FROM work w ORDER BY w.id""")]
    readings = history.readings(con)
    read = {book.id for book in books if book.id in loved or readings.get(book.id, history.Reading()).status != "unread"}
    owned = {work for (work,) in con.execute("SELECT work_id FROM copy WHERE status = 'present'")}
    members = defaultdict(list)
    for book in books:
        members[book.series].append(book)
    parents, starts = {}, {}
    for series, parent, start in con.execute("SELECT id, parent_id, entry_work_id FROM series"):
        parents[series], starts[series] = parent, start
    series_of = {book.id: book.series for book in books}
    started = set()
    for work in read:
        series = series_of[work]
        while series is not None and series not in started:
            started.add(series)
            series = parents[series]

    def next_book(series: int) -> int | None:
        above = series
        while (parent := parents[above]) is not None:
            above = parent
            if starts[above] and above not in started:
                return starts[above]  # the reader says where to start this whole universe
        return _next(members[series], read, owned, starts[series])

    following = {series: next_book(series) for series in parents}
    return [pick for pick in ranked if series_of[pick.work_id] is None or following[series_of[pick.work_id]] == pick.work_id]


def _next(books: list[Book], read: Collection[int], owned: Collection[int], start: int | None) -> int | None:
    """The start of a series, or the next unread book after the last one read. None if that isn't known or owned."""
    done = [book.last_number or book.number for book in books if book.id in read and book.number is not None]
    began = any(book.id in read for book in books)
    if start and not began:
        return start
    ahead = sorted((book for book in books if book.id in owned and book.id not in read and book.number is not None
                    and book.work_type not in SHORT_STORIES and (not done or book.number > max(done))),
                   key=lambda book: (book.number, book.last_number is not None, book.id))  # one book before an omnibus
    if not ahead or (not began and ahead[0].number > FIRST):
        return None
    return ahead[0].id


def fill(con: sqlite3.Connection, ranked: Sequence[Pick], shown: Sequence[int] = (), gone: Collection[int] = ()) -> list[Pick]:
    """The best picks to add to those already shown. `gone` books, such as one just marked as read, don't come back."""
    people = defaultdict(list)
    for work, person in con.execute("SELECT work_id, person_id FROM work_author"):
        people[work].append(person)
    count = Counter(person for work in shown for person in people[work])
    added: list[Pick] = []
    for pick in ranked:
        if len(shown) + len(added) >= PICKS:
            break
        authors = people[pick.work_id]
        if pick.work_id in shown or pick.work_id in gone or any(count[person] >= PER_AUTHOR for person in authors):
            continue
        count.update(authors)
        added.append(pick)
    return added


def best_copy(con: sqlite3.Connection, work: int, wishes: Wishes, prefer_cleaned: bool) -> sqlite3.Row:
    """The owned copy to offer. A dramatization or other version is only offered if there is nothing else."""
    cleaned = wishes["version"] == "cleaned" or (wishes["version"] == NOT_SAID and prefer_cleaned)
    versions = ("cleaned", "original") if cleaned else ("original", "cleaned")
    copies = con.execute("SELECT * FROM copy WHERE work_id = ? AND status = 'present' ORDER BY id", (work,)).fetchall()
    if wishes["format"] != NOT_SAID:
        copies = [copy for copy in copies if copy["medium"] == MEDIUM[wishes["format"]]]
    return min(copies, key=lambda copy: (versions.index(copy["version_kind"]) if copy["version_kind"] in versions else 2,
                                         MEDIA.index(copy["medium"])))
