"""Turns ranked books into the picks to show: the right book of each series, some variety, and which copy (REC-6).

The rank stays as it is. A book is only passed over, and the next best takes its place.
"""
from __future__ import annotations

import math
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from typing import NamedTuple

from . import history, missing
from .filters import MEDIUM, SHORT_STORIES
from .lookup import places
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
    """Without the books that aren't the next one to read in their series. `loved` is as in `next_in_series`.
    All the books stay of a series that can be read in any order: `fill` takes one of them at a time.

    A pick gets a note if a book before it is missing from the library.
    """
    if wishes["short_stories"]:  # a collection is never the start of a series, but here it's what was asked for
        return list(ranked)
    following, free = next_in_series(con, loved), any_order(con)
    series_of = dict(con.execute("SELECT id, series_id FROM work").fetchall())
    found = []
    for pick in ranked:
        series = series_of[pick.work_id]
        work, note = following.get(series, (0, ""))
        if series is None or pick.work_id in free:
            found.append(pick)
        elif work == pick.work_id:
            found.append(pick._replace(note=note))
    return found


def any_order(con: sqlite3.Connection) -> dict[int, int]:
    """The books whose series can be read in any order, each with its series."""
    return dict(con.execute("SELECT w.id, s.id FROM work w JOIN series s ON s.id = w.series_id WHERE s.any_order").fetchall())


def next_owned(con: sqlite3.Connection, work: int, loved: Collection[int] = ()) -> tuple[int, str] | None:
    """The next book to read after this one in its series, and a note if a book in between isn't owned. None if there is none."""
    [series] = con.execute("SELECT series_id FROM work WHERE id = ?", (work,)).fetchone()
    return next_in_series(con, {work, *loved}).get(series)


def next_in_series(con: sqlite3.Connection, loved: Collection[int] = ()) -> dict[int, tuple[int, str]]:
    """The book to read now in every series that has one, as `next_owned`, in one go: a library can have a thousand series.

    The picks and every page go by this one rule. `loved` books, from the settings, count as read.
    The book isn't owned if the reader wants to start with such a book. Until a universe is started, its start goes before
    every series in it, and that can be a book of another series than the one asked about.
    If the order doesn't matter, it's the first unread one, and nothing is said about missing books.
    """
    books, read, owned, begun = _books(con, loved)
    members = defaultdict(list)
    for book in books:
        members[book.series].append(book)
    series_of = {book.id: book.series for book in books}
    rows = con.execute("SELECT id, parent_id, entry_work_id, any_order FROM series").fetchall()
    parents, starts = {row["id"]: row["parent_id"] for row in rows}, {row["id"]: row["entry_work_id"] for row in rows}
    started = set()  # also every universe around a series that was started
    for work in begun:
        series = series_of[work]
        while series is not None and series not in started:
            started.add(series)
            series = parents[series]

    def following(series: int) -> int | None:
        above = series
        while (parent := parents[above]) is not None:
            above = parent
            if starts[above] and above not in started and starts[above] not in read:
                return starts[above]  # the reader says where to start this whole universe
        start = starts[series]
        if start and series_of[start] != series and series in started:
            start = None  # it was started in another of its series, which goes on by itself
        return _next(members[series], read, owned, begun, start)

    found = {}
    for series, _parent, _start, free in rows:
        if free:
            left = [book for book in members[series] if book.id in owned and book.id not in read]
            if left:
                found[series] = (min(left, key=lambda book: (book.number is None, book.number, book.id)).id, "")
        elif work := following(series):
            found[series] = (work, _gap(members[series_of[work]], read, owned, work))
    return found


def gives_away(con: sqlite3.Connection, work: int, loved: Collection[int] = ()) -> bool:
    """Whether the description of this book can tell what happens in earlier ones that the reader isn't done with (SER-5).

    Never for the book to read now, unless one before it is missing. `loved` is as in `next_in_series`.
    """
    books, read, _owned, _begun = _books(con, loved)
    this = next(book for book in books if book.id == work)
    if this.series is None or work in read or work in any_order(con) or (this.number is not None and this.number <= FIRST):
        return False
    if next_in_series(con, loved).get(this.series) == (work, ""):
        return False
    others = [book for book in books if book.series == this.series and book.id != work]
    if this.number is None:  # any other book can come before it
        return any(book.id not in read for book in others)
    before = {book.number for book in others if book.number is not None and book.number < this.number}
    if this.number <= missing.LAST:
        before |= set(range(FIRST, math.ceil(this.number)))
    return not before <= places((book.number, book.last_number) for book in others if book.id in read)


def _books(con: sqlite3.Connection, loved: Collection[int] = ()) -> tuple[list[Book], set[int], set[int], set[int]]:
    """Every book, the ones the reader is done with or started, the owned ones, and the ones that begin their series.

    "Life is too short" is about one book only: a series where nothing else was said is still a new one."""
    books = [Book(*row) for row in con.execute("""
        SELECT w.id, w.series_id, w.series_number,
               (SELECT max(series_last_number) FROM copy WHERE work_id = w.id AND status = 'present'), w.work_type
        FROM work w ORDER BY w.id""")]
    known = {work: reading for work, reading in history.readings(con).items() if reading.status != "unread"}
    owned = {work for (work,) in con.execute("SELECT work_id FROM copy WHERE status = 'present'")}
    return books, {*known, *loved}, owned, {work for work, reading in known.items() if reading.begun} | set(loved)


def _next(books: list[Book], read: Collection[int], owned: Collection[int], begun: Collection[int], start: int | None) -> int | None:
    """The start of a series, or the next unread book after the last one read. None if that isn't known or owned."""
    done = [book.last_number or book.number for book in books if book.id in read and book.number is not None]
    began = any(book.id in read for book in books)
    if start and start not in read and not any(book.id in begun for book in books):
        return start
    ahead = sorted((book for book in books if book.id in owned and book.id not in read and book.number is not None
                    and book.work_type not in SHORT_STORIES and (not done or book.number > max(done))),
                   key=lambda book: (book.number, book.last_number is not None, book.id))  # one book before an omnibus
    if not ahead or (not began and ahead[0].number > FIRST):
        return None
    return ahead[0].id


def _gap(books: list[Book], read: Collection[int], owned: Collection[int], work: int) -> str:
    """Names the whole numbers between the last book read and this one that aren't owned. Empty if there are none."""
    number = next((book.number for book in books if book.id == work), None)  # a universe can start in one of its parts
    if number is None or not any(book.id in read for book in books):
        return ""
    done = [book.last_number or book.number for book in books if book.id in read and book.number is not None]
    here = [(book.number, book.last_number or book.number) for book in books if book.id in owned and book.number is not None]
    missing = [place for place in range(math.floor(max(done, default=0)) + 1, math.ceil(number))
               if not any(first <= place <= last for first, last in here)]
    if not missing:
        return ""
    if len(missing) == 1:
        return f"Book {missing[0]} comes before this, and the app can't find it in your library."
    return (f"{len(missing)} books come before this, starting with book {missing[0]},"
            " and the app can't find them in your library.")


def fill(con: sqlite3.Connection, ranked: Sequence[Pick], shown: Sequence[int] = (), gone: Collection[int] = (),
         full: bool = False) -> list[Pick]:
    """The best picks to add to those already shown. `gone` books, such as one just marked as read, don't come back.

    `full`: if nothing else is left, more books of a series that can be read in any order fill the set.
    """
    people = defaultdict(list)
    for work, person in con.execute("SELECT work_id, person_id FROM work_author"):
        people[work].append(person)
    count = Counter(person for work in shown for person in people[work])
    free = any_order(con)
    begun = {free[work] for work in shown if work in free}
    added: list[Pick] = []
    for pick in ranked:
        if len(shown) + len(added) >= PICKS:
            break
        authors = people[pick.work_id]
        if pick.work_id in shown or pick.work_id in gone or any(count[person] >= PER_AUTHOR for person in authors):
            continue
        if series := free.get(pick.work_id):
            if series in begun:
                continue  # one book of a series at a time
            begun.add(series)
        count.update(authors)
        added.append(pick)
    if full:
        used = {*shown, *gone, *(pick.work_id for pick in added)}
        rest = [pick for pick in ranked if pick.work_id in free and pick.work_id not in used]
        added += rest[:max(0, PICKS - len(shown) - len(added))]
    return added


def pages(con: sqlite3.Connection, ranked: Sequence[Pick], number: int) -> tuple[list[Pick], list[Pick]]:
    """The picks on the first `number` pages together, and those that "Show more" adds. Every page has its own variety."""
    shown: list[Pick] = []
    more = fill(con, ranked)
    for _ in range(number):
        if not more:
            break
        shown += more
        done = {pick.work_id for pick in shown}
        more = fill(con, [pick for pick in ranked if pick.work_id not in done], full=True)
    return shown, more


def best_copy(con: sqlite3.Connection, work: int, wishes: Wishes, prefer_cleaned: bool) -> sqlite3.Row:
    """The owned copy to offer. A dramatization or other version is only offered if there is nothing else."""
    cleaned = wishes["version"] == "cleaned" or (wishes["version"] == NOT_SAID and prefer_cleaned)
    versions = ("cleaned", "original") if cleaned else ("original", "cleaned")
    copies = con.execute("SELECT * FROM copy WHERE work_id = ? AND status = 'present' ORDER BY id", (work,)).fetchall()
    if wishes["format"] != NOT_SAID:
        copies = [copy for copy in copies if copy["medium"] == MEDIUM[wishes["format"]]]
    return min(copies, key=lambda copy: (versions.index(copy["version_kind"]) if copy["version_kind"] in versions else 2,
                                         MEDIA.index(copy["medium"])))
