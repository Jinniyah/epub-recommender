"""The pages of the wish list (TRK-10) and of the books missing from a series (SER-7)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request

from . import missing, wish_list
from .errors import AppError

SERIES = 20  # for each "Show more"


def add_wish_pages(app: Flask, library: Callable[[], sqlite3.Connection], saved: Callable[[int, str], int], sent: Callable[..., dict[str, Any]], csv: Path) -> None:

    def item(number: int) -> tuple[int, dict[str, Any]]:
        """Its place on the list, from 1, and what is known about it."""
        for place, found in enumerate(wish_list.items(library()), 1):
            if found["id"] == number:
                return place, found
        raise AppError("That list has changed. Refresh the page and try again.")

    @app.get("/wish-list")
    def wishes_page():
        con = library()
        return render_template("wish_list.html", books=wish_list.items(con), arrived=wish_list.arrived(con), longest=wish_list.LONGEST)

    @app.post("/wish-list")
    def add_wish():
        con, typed = library(), sent(title="", author="", already_read=False)
        number = wish_list.add(con, typed["title"], typed["author"], typed["already_read"], date.today())
        return jsonify(message=f"“{item(number)[1]['name']}” is on your wish list.", undo={"url": "/wish-list/take-off", "data": {"books": [number]}})

    @app.post("/wish-list/<int:number>/place")
    def move_wish(number: int):
        con, place = library(), sent(place=0)["place"]
        total, name = len(wish_list.items(con)), item(number)[1]["name"]
        if not 1 <= place <= total:
            raise AppError("That list has changed. Refresh the page and try again.")
        wish_list.move(con, number, place)
        return jsonify(message=f"“{name}” is now number {place} of {total}.")

    @app.post("/wish-list/<int:number>/off")
    def take_wish_off(number: int):
        place, found = item(number)
        wish_list.take_off(library(), [number])
        return jsonify(message=f"“{found['name']}” is off your wish list.", undo={"url": f"/wish-list/{number}/back", "data": {"place": place}})

    @app.post("/wish-list/<int:number>/back")
    def put_wish_back(number: int):
        wish_list.put_back(library(), number, max(1, sent(place=1)["place"]))
        return jsonify(message="Undone.")

    @app.post("/wish-list/take-off")
    def undo_adding():
        numbers = sent(books=[])["books"]
        if not all(type(number) is int for number in numbers):
            raise AppError("The app didn't understand that. Refresh the page and try again.")
        wish_list.take_off(library(), numbers)
        return jsonify(message="Undone.")

    @app.post("/wish-list/<int:number>/title")
    def name_wish(number: int):
        """For a book of which only the place in its series is known."""
        con, title, before = library(), sent(title="")["title"], item(number)[1]
        wish_list.name(con, number, title)
        return jsonify(message=f"Saved as “{item(number)[1]['name']}”.", undo={"url": f"/wish-list/{number}/title", "data": {"title": before["title"] or ""}})

    @app.get("/missing")
    def missing_books():
        con, started, page = library(), request.args.get("show") == "started", max(1, request.args.get("pages", 1, int))
        found = [series for series in missing.find(con) if series.started or not started]
        shown = found[:SERIES * page]
        return render_template("missing.html", series=[series._asdict() | {"author": missing.author_of(con, series.id)} for series in shown],
                               started=started, total=len(found), books=sum(len(series.gaps) for series in found), page=page,
                               more=found[len(shown)].id if len(found) > len(shown) else None, wishes=len(wish_list.items(con)))

    @app.post("/series/<int:number>/wish")
    def wish_for_places(number: int):
        """One missing book of a series, or all of them."""
        con, numbers = library(), sent(numbers=[])["numbers"]
        found = missing.find(con, saved(number, "series"))
        known = {gap.number: gap.title for gap in found[0].gaps if not gap.wish} if found else {}
        if not numbers or any(type(place) is not int or place not in known for place in numbers):
            raise AppError("That list has changed. Refresh the page and try again.")
        added = wish_list.add_places(con, number, [(place, known[place]) for place in sorted(set(numbers))], missing.author_of(con, number), date.today())
        what = f"Book {numbers[0]}" if len(added) == 1 else f"{len(added)} books"
        return jsonify(message=f"{what} of {found[0].name} {'is' if len(added) == 1 else 'are'} on your wish list.",
                       undo={"url": "/wish-list/take-off", "data": {"books": added}})

    @app.post("/wish-list/csv")
    def save_wishes():
        total = wish_list.save_csv(library(), csv)
        return jsonify(message=f"Saved {'one book' if total == 1 else f'{total} books'} as {csv.name}, in the app's {csv.parent.name} folder.", stay=True)
