"""The pages to look something up: the search box, a series and an author (LKP-2). They read the same facts as the CLI."""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from . import cards, history, lookup, missing, picks, tastes
from .details import cover_path
from .errors import AppError
from .names import natural
from .page_tools import library, saved, sent_data, tools

pages = Blueprint("finding", __name__)
HITS = 10  # of each kind, for each "Show more"
ROWS = 30
NAMED = 5  # titles, where any book of a series can be read
Facts = lookup.Facts


def page_number() -> int:
    return max(1, request.args.get("pages", 1, int))


@pages.get("/lookup")
def look_up():
    con, text = library(), request.args.get("q", "").strip()[:200]
    found = {kind: lookup.KINDS[kind].find(con, text) for kind in ("author", "series", "book")}
    total = sum(map(len, found.values()))
    if total == 1:
        [(kind, [hit])] = [(kind, hits) for kind, hits in found.items() if hits]
        return redirect(url_for({"book": "book.book", "author": ".author", "series": ".series"}[kind], number=hit.id))
    most = HITS * page_number()
    shown = {kind: [hit.id for hit in hits[:most]] for kind, hits in found.items()}
    more = next((f"{kind}-{hits[most].id}" for kind, hits in found.items() if len(hits) > most), None)
    return render_template("lookup.html", sought=text, total=total, counts={kind: len(hits) for kind, hits in found.items()},
                           authors=[_author_line(con, person) for person in shown["author"]],
                           series=[_series_line(con, number) for number in shown["series"]],
                           books=rows(con, lookup.books(con, shown["book"]), tools().covers), more=more, page=page_number())


@pages.get("/authors/<int:number>")
def author(number: int):
    con, left = library(), ROWS * page_number()
    facts = lookup.author(con, saved(number, "person"))
    every = [item for group in facts["series"] for item in group["books"]]
    shown = {item["id"]: item for item in rows(con, every[:left], tools().covers)}
    groups = [group | {"books": [shown[item["id"]] for item in group["books"] if item["id"] in shown]} for group in facts["series"]]
    return render_template("author.html", number=number, name=natural(facts["name"]),
                           others=[natural(name) for name in facts["other_names"]],
                           groups=[group for group in groups if group["books"]], owned=sum(item["owned"] for item in every),
                           read=sum(item["status"] == "read" for item in every), shown=len(shown), total=len(every),
                           more=every[left]["id"] if len(every) > left else None, page=page_number())


@pages.get("/series/<int:number>")
def series(number: int):
    con = library()
    facts = lookup.series(con, saved(number, "series"))
    books = rows(con, facts["books"], tools().covers)
    places = _with_gaps(books, missing.find(con, number))
    following = picks.next_in_series(con, tastes.loved_works(con, tools().settings.preferences))
    parts = _parts(con, number, following)
    return render_template("series.html", number=number, facts=facts, books=books, places=places, shelf=_shelf(places),
                           authors=_people(con, number),
                           progress=progress(books), last_read=last_read(books), parts=parts,
                           in_parts=progress([book for part in parts for book in part["books"]]),
                           above=con.execute("SELECT id, name FROM series WHERE id = (SELECT parent_id FROM series WHERE id = ?)",
                                             (number,)).fetchone(),
                           contains=con.execute("SELECT id, name FROM series WHERE parent_id = ? ORDER BY name", (number,)).fetchall(),
                           begun=any(book["begun"] for book in books),
                           start=con.execute("SELECT entry_work_id FROM series WHERE id = ?", (number,)).fetchone()[0],
                           **next_step(books, following.get(number), _start(con, following.get(number)), facts["any_order"]))


@pages.post("/series/<int:number>/any-order")
def set_any_order(number: int):
    con, on = library(), sent_data(on=False)["on"]
    with con:
        con.execute("UPDATE series SET any_order = ? WHERE id = ?", (on, saved(number, "series")))
    return jsonify(message="The app can suggest any of these books now." if on else "The app goes by the numbers again.",
                   undo={"url": f"/series/{number}/any-order", "data": {"on": not on}})


@pages.post("/series/<int:number>/begin")
def begin_series(number: int):
    """Which book the reader wants to start a series with. 0: the first one by number."""
    con, work = library(), _number(sent_data(work="0")["work"])
    if work and con.execute("SELECT 1 FROM work WHERE id = ? AND series_id = ?", (work, saved(number, "series"))).fetchone() is None:
        raise AppError("That book isn't in this series.")
    [before] = con.execute("SELECT entry_work_id FROM series WHERE id = ?", (saved(number, "series"),)).fetchone()
    with con:
        con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (work or None, number))
    return jsonify(message="The app will suggest that book first." if work else "The app will suggest the first book by number.",
                   undo={"url": f"/series/{number}/begin", "data": {"work": str(before or 0)}})


def rows(con: sqlite3.Connection, books: Sequence[Facts], covers: Path) -> list[Facts]:
    """What a list of books shows about each: its place, copies, cover and reading status."""
    readings, listed, copies = history.readings(con), set(history.tbr(con)), defaultdict(list)
    for copy in con.execute("""SELECT id, work_id, medium, version_kind FROM copy WHERE status = 'present'
                               AND work_id IN (SELECT value FROM json_each(?)) ORDER BY id""",
                            (json.dumps([book["id"] for book in books]),)):
        copies[copy["work_id"]].append(copy)
    unread = history.Reading()
    return [book | {"now": history.choice_of(reading := readings.get(book["id"], unread), book["id"] in listed),
                    "begun": reading.begun, "last_read": reading.last_read,
                    "place": f"{book['series_number']:g}" if book["series_number"] is not None else "Not sure",
                    "authors": " and ".join(natural(name) for name in (book["authors"] or "").split("; ") if name),
                    "cover": next((copy["id"] for copy in copies[book["id"]] if cover_path(covers, copy["id"]).is_file()), 0),
                    "formats": ", ".join(dict.fromkeys(map(cards.format_of, copies[book["id"]])))} for book in books]


def _parts(con: sqlite3.Connection, number: int, following: Mapping[int, tuple[int, str]]) -> list[Facts]:
    """The smaller series in this one, each with its books."""
    found = lookup.with_parts(con, number)[1:]
    if not found:
        return []
    books = {book["id"]: book for book in rows(con, [book for part in found for book in part["books"]], tools().covers)}
    gaps = {series.id: series for series in missing.find(con)}
    parts = []
    for part in found:
        mine = [books[book["id"]] for book in part["books"]]
        parts.append(part | {"books": mine, "places": _with_gaps(mine, [gaps[part["id"]]] if part["id"] in gaps else []),
                             "progress": progress(mine), "last_read": last_read(mine)}
                     | next_step(mine, following.get(part["id"]), _start(con, following.get(part["id"])), part["any_order"]))
    return parts


def _start(con: sqlite3.Connection, following: tuple[int, str] | None) -> list[Facts]:
    """For `next_step`: a series can start with a book of another one in the same universe."""
    return lookup.books(con, [following[0]]) if following else []


def _with_gaps(books: Sequence[Facts], found: Sequence[missing.Series]) -> list[Facts]:
    """The books of a series with the missing ones in their places. A missing one can be a book that was in the library before."""
    gaps = {gap.number: gap for series in found for gap in series.gaps}
    known = [book | {"gap": gaps.pop(book["series_number"], None)} for book in books]
    empty = [{"id": 0, "series_number": number, "place": str(number), "gap": gap, "owned": False} for number, gap in gaps.items()]
    return sorted(known + empty, key=lambda book: (book["series_number"] is None, book["series_number"] or 0))


def _shelf(places: Sequence[Facts]) -> list[Facts]:
    """The row of covers. Missing books next to each other share one empty place."""
    shelf: list[Facts] = []
    for book in places:
        if book["owned"]:
            shelf.append(book)
        elif book["gap"] and shelf and not shelf[-1]["owned"]:
            shelf[-1] = shelf[-1] | {"until": book["place"]}
        elif book["gap"]:
            shelf.append(book)
    return shelf


def _people(con: sqlite3.Connection, series: int) -> list[Facts]:
    return [{"id": person, "name": natural(name)} for person, name in con.execute(
        "SELECT p.id, p.name FROM series_person s JOIN person p ON p.id = s.person_id WHERE s.series_id = ? ORDER BY p.name", (series,))]


def _author_line(con: sqlite3.Connection, person: int) -> Facts:
    facts = lookup.author(con, person)
    owned = sum(book["owned"] for group in facts["series"] for book in group["books"])
    return {"id": person, "name": natural(facts["name"]), "line": f"You own {owned} book{'' if owned == 1 else 's'}."}


def _series_line(con: sqlite3.Connection, series: int) -> Facts:
    [name] = con.execute("SELECT name FROM series WHERE id = ?", (series,)).fetchone()
    people = " and ".join(person["name"] for person in _people(con, series))
    return {"id": series, "name": name, "line": f"{people}. {lookup.owned_of_series(con, series)}".removeprefix(". ")}


def progress(books: Sequence[Facts]) -> str:
    read = [book["owned"] for book in books if book["now"] in ("read", "loved")]
    owned, elsewhere = sum(read), len(read) - sum(read)
    others = f"{elsewhere} that {'isn' if elsewhere == 1 else 'aren'}'t in your library" if elsewhere else ""
    if owned:
        return f"You've read {owned} of the {sum(book['owned'] for book in books)} you own{f', and {others}' if others else ''}."
    if others:
        return f"You've read {others}."
    if any(book["now"] == "didnt_finish" for book in books) and not any(book["owned"] and book["now"] != "didnt_finish" for book in books):
        owned = sum(book["owned"] for book in books)
        return f"You gave up on {owned} of the {owned} you own." if owned else "You gave up on every book you tried."
    return "You've started this series." if any(book["begun"] for book in books) else "You haven't started this series."


def last_read(books: Sequence[Facts]) -> str:
    """Such as "Last read in March 2026.". Empty if no date is known."""
    day = max((book["last_read"] for book in books if book["last_read"]), key=history.about, default=None)
    return f"Last read in {day if len(day) == 4 else f'{history.about(day):%B %Y}'}." if day else ""


def next_step(books: Sequence[Facts], following: tuple[int, str] | None, others: Sequence[Facts] = (),
              any_order: bool = False) -> Facts:
    """The book to read now and why. `can_start` is that book, if a button can start it. `others` has it if it's in another series."""
    def named(book: Facts) -> str:
        return (f"book {book['place']}, " if book["series_number"] is not None else "") + book["title"]
    if reading := next((book for book in books if book["now"] == "reading"), None):
        return {"step": f"You're reading {named(reading)}.", "why": "", "can_start": None}
    if following is None:
        left = [book["series_number"] for book in books if book["owned"] and book["now"] in ("unread", "tbr")]
        why = ("No unread book that you own has a number that says it comes next." if any(number is not None for number in left)
               else "The app doesn't know the order." if left else "No book that you own is left to read.")
        return {"step": "No next book.", "why": why, "can_start": None}
    if any_order:
        left = [f"“{book['title']}”" for book in books if book["owned"] and book["now"] in ("unread", "tbr")]
        named_ones = ", ".join(left[:NAMED]) + (f", and {len(left) - NAMED} more" if len(left) > NAMED else "")
        return {"step": "Read any of these:" if len(left) > 1 else "One is left:", "why": f"{named_ones}.", "can_start": None}
    book, note = next((book for book in books if book["id"] == following[0]), None), following[1]
    if book is None:
        book = next(book for book in others if book["id"] == following[0])
        book = book | {"series_number": None, "title": f"{book['title']}, from {book['series']}"}
    if not book["owned"]:
        return {"step": f"Start with {named(book)}.", "why": "The app can't find it in your library.", "can_start": None}
    begun = any(book["begun"] for book in books)
    return {"step": f"{'Next is' if begun else 'Start with'} {named(book)}.",
            "why": note or ("It comes after the last one you read or gave up on." if begun else ""), "can_start": book["id"]}


def _number(text: str) -> int:
    if not text.isdecimal() or len(text) > 18:
        raise AppError("Choose a book from the list.")
    return int(text)
