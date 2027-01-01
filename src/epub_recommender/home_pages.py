"""Home with its daily picks, the books in progress and the TBR list (UI-4, EXP-1, TRK-9)."""
from __future__ import annotations

import random
from datetime import date

from flask import Blueprint, jsonify, render_template

from . import daily, enrich, finding, folders, history, lookup, ordering, wish_list, wishes
from .errors import AppError
from .page_tools import library, sent_data, title_of, tools
from .search_pages import card

pages = Blueprint("home", __name__)
IDEAS = ("a cozy fantasy with a lot of humor, an easy read", "a fast space adventure, nothing above PG-13",
         "a true story about the sea", "something sad with a hopeful end, on audio")


@pages.get("/")
def home():
    con, now = library(), history.in_progress(library())
    start = enrich.first_steps(con, tools().settings.llm)
    reading = [book | {"since": now[book["id"]], "digital": bool(folders.digital_copies(con, book["id"]))}
               for book in finding.rows(con, lookup.books(con, list(now)), tools().covers)]
    listed = set(history.tbr(con))
    slots = [{"number": number, "name": slot.name, "others": slot.others, "known": bool(daily.genres(slot.name)),
              "book": slot.pick and card(slot.pick, wishes.silent(), listed)}
             for number, slot in enumerate([] if start else daily.today(con, tools().settings, date.today(), random.Random()))]
    return render_template("home.html", start=start, reading=reading, ideas=IDEAS, slots=slots, arrived=len(wish_list.arrived(con)))


@pages.post("/daily/another")
def other_daily_picks():
    """Another pick in one slot, or in all of them."""
    slot = sent_data(slot="")["slot"]
    before = daily.another(library(), tools().settings, [slot] if slot else tools().settings.app.daily_picks, date.today(), random.Random())
    return jsonify(message="Here is another book." if slot else "Here are other books.", mark=True,
                   undo={"url": "/daily/back", "data": {"before": before}})


@pages.post("/daily/back")
def daily_picks_back():
    daily.back(library(), sent_data(before=0)["before"], date.today())
    return jsonify(message="Undone. These are the picks from before.")


@pages.post("/reading/<int:work>/place")
def move_book(work: int):
    """Another place in the list of books in progress."""
    return move(ordering.READING, list(history.in_progress(library())), work)


@pages.get("/tbr")
def tbr():
    con = library()
    return render_template("tbr.html", books=finding.rows(con, lookup.books(con, history.tbr(con)), tools().covers))


@pages.post("/tbr/<int:work>/place")
def move_tbr(work: int):
    return move(ordering.TBR, history.tbr(library()), work)


def move(name: str, now: list[int], work: int):
    con, place = library(), sent_data(place=0)["place"]
    if work not in now or not 1 <= place <= len(now):
        raise AppError("That list has changed. Refresh the page and try again.")
    with con:
        ordering.move(con, name, now, work, place)
    return jsonify(message=f"“{title_of(work)}” is now number {place} of {len(now)}.")
