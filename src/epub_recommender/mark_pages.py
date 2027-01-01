"""Marking many books as read in one step: a series, an author, or the earlier books of a series (TRK-2)."""
from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date

from flask import Blueprint, abort, jsonify, render_template, request

from . import history, lookup, picks
from .errors import AppError
from .names import natural
from .page_tools import library, saved, sent_data, title_of

pages = Blueprint("mark", __name__)
LEFT = {"read": "read already", "reading": "in progress", "didnt_finish": "marked “Life is too short”"}


@pages.get("/mark-read")
def ask():
    """The panel with the books that would change, all ticked. Nothing is saved yet."""
    con = library()
    kind, number = next(((kind, request.args.get(kind, type=int)) for kind in ("series", "author", "before")
                         if kind in request.args), ("", None))
    if number is None:
        abort(404)
    if kind == "author":
        facts = lookup.author(con, saved(number, "person"))
        name, groups = natural(facts["name"]), [(group["name"] or "Not in a series", group["books"]) for group in facts["series"]]
    elif kind == "series":
        found = lookup.with_parts(con, saved(number, "series"))
        name, groups = found[0]["name"], [(series["name"], series["books"]) for series in found]
    else:
        books = earlier(con, saved(number, "work"))
        name, groups = f"The books before {title_of(number)}", [(books[0]["series"], books)] if books else []
    owned = [book for _name, books in groups for book in books if book["owned"]]
    left = Counter(book["status"] for book in owned if book["status"] != "unread")
    groups = [(title, [book for book in books if book["owned"] and book["status"] == "unread"]) for title, books in groups]
    return render_template("mark_read.html", name=name, groups=[group for group in groups if group[1]], count=len(owned) - left.total(),
                           left=[f"{count} {LEFT[status]}" for status, count in left.items()], today=date.today().isoformat())


@pages.post("/mark-read")
def mark():
    con, sent = library(), sent_data(books=[], date="")
    if not all(isinstance(book, str) and book.isdecimal() and len(book) < 18 for book in sent["books"]):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    number, count = history.mark_read(con, [int(book) for book in sent["books"]], sent["date"], date.today())
    return jsonify(message=f"Marked {_books(count)} as read.", undo={"url": f"/marked/{number}/undo", "data": {}}, mark=True)


@pages.post("/marked/<int:number>/undo")
def take_back(number: int):
    kept = history.take_back_many(library(), saved(number, "event_log"))
    names = ", ".join(f"“{title_of(work)}”" for work in kept)
    return jsonify(message=f"Undone, except for {names}: changed again since." if kept else "Undone.")


def earlier(con: sqlite3.Connection, work: int) -> list[lookup.Facts]:
    """The owned books with a lower number in the same series that have no history. One without a number is never earlier, and none
    is if the order doesn't matter."""
    [book] = lookup.books(con, [work])
    if book["series_id"] is None or book["series_number"] is None or work in picks.any_order(con):
        return []
    return [other for other in lookup.in_series(con, book["series_id"]) if other["owned"] and other["status"] == "unread"
            and other["series_number"] is not None and other["series_number"] < book["series_number"]]


def offer(con: sqlite3.Connection, work: int) -> str:
    """What the message bar asks after a book was started or read. Empty if there are no earlier ones."""
    books = earlier(con, work)
    return render_template("earlier.html", work=work, places=lookup.spans({book["series_number"] for book in books})) if books else ""


def _books(count: int) -> str:
    return "one book" if count == 1 else f"{count} books"
