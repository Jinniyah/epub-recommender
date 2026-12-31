"""The page of the wish list (TRK-10)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template

from . import wish_list
from .errors import AppError


def add_wish_pages(app: Flask, library: Callable[[], sqlite3.Connection], sent: Callable[..., dict[str, Any]], csv: Path) -> None:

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

    @app.post("/wish-list/csv")
    def save_wishes():
        total = wish_list.save_csv(library(), csv)
        return jsonify(message=f"Saved {'one book' if total == 1 else f'{total} books'} as {csv.name}, in the app's {csv.parent.name} folder.", stay=True)
