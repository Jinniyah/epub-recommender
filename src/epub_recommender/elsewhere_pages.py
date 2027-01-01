"""The panel to add a book that the reader read elsewhere, and removing one again (TRK-9)."""
from __future__ import annotations

from datetime import date
from typing import Any

from flask import Blueprint, current_app, jsonify, render_template, request

from . import edits, elsewhere, lookup, mark_pages, missing, names
from .book_pages import OPINIONS
from .page_tools import library, saved, sent_data, title_of
from .wish_pages import item

pages = Blueprint("elsewhere", __name__)


@pages.get("/elsewhere")
def ask():
    """The form, filled in as far as the book is known: from a place in a series, or from the wish list."""
    wish, series = request.args.get("wish", type=int), request.args.get("series", type=int)
    known: dict[str, Any] = {}
    if wish is not None:
        known = item(wish)[1]
        series, known["number"] = known["series_id"], known["series_number"]
    elif series is not None:
        number = request.args.get("number", type=int)
        gaps = [gap for found in missing.find(library(), saved(series, "series")) for gap in found.gaps if gap.number == number]
        known = {"title": gaps[0].title if gaps else None, "author": missing.author_of(library(), series), "number": number}
    if series is not None:
        known |= {"series_id": series, "series": library().execute("SELECT name FROM series WHERE id = ?", (series,)).fetchone()[0]}
    return render_template("elsewhere.html", known=known, opinions=OPINIONS, today=date.today(), longest=edits.LONGEST["title"])


@pages.post("/elsewhere")
def add():
    con, sent = library(), sent_data(**dict.fromkeys(elsewhere.FIELDS, "") | {"status": "read"}, describe=False, owned=0)
    if sent["rating"] not in ("", *map(str, OPINIONS)):
        sent["rating"] = ""
    done = elsewhere.add(con, sent, date.today(), sent["owned"])
    title = title_of(done.work)
    if not done.change:
        [book] = lookup.books(con, [done.work])
        again = {name: sent[name] for name in elsewhere.FIELDS} | {"owned": done.work}
        return jsonify(ask=render_template("owned_already.html", book=book, again=again, reading=sent["status"] == "reading",
                                           author=" and ".join(map(names.natural, (book["authors"] or "").split("; ")))))
    undo = {"url": f"/{'changes' if done.owned else 'elsewhere'}/{done.change}/undo", "data": {}}
    message = f"Started “{title}”. It's on Home." if sent["status"] == "reading" else f"“{title}” is in “My reading”."
    reply = {"message": message, "undo": undo, "more": mark_pages.offer(con, done.work)}
    if sent["describe"] and not done.owned and not current_app.config.get("DEMO") and not lookup.current_profiles(con, done.work):
        reply |= {"message": f"{message} The AI is describing it now.",
                  "then": {"url": f"/books/{done.work}/describe",
                           "failed": f"{message} But the AI hasn't described it, so your rating can't teach the app yet. You can ask again"
                                     " on the book's page. What went wrong:"}}
    return jsonify(reply)


@pages.post("/elsewhere/<int:number>/undo")
def take_back(number: int):
    elsewhere.take_back(library(), saved(number, "event_log"))
    return jsonify(message="Undone.")


@pages.post("/books/<int:work>/remove")
def remove(work: int):
    title = title_of(saved(work, "work"))
    number = elsewhere.remove(library(), work)
    return jsonify(go="/my-reading", message=f"“{title}” is removed, with its dates and rating.",
                   undo={"url": f"/removed/{number}/undo", "data": {}})


@pages.post("/removed/<int:number>/undo")
def put_back(number: int):
    elsewhere.put_back(library(), saved(number, "event_log"))
    return jsonify(message="Undone.")
