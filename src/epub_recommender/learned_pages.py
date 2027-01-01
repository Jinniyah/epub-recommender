"""What the app has learned from answers and ratings, and taking any of it back (SET-5)."""
from __future__ import annotations

from datetime import date
from typing import Any

from flask import Blueprint, jsonify, render_template

from . import learned
from .config import CONFIG_PATH
from .errors import AppError
from .lookup import current_profiles
from .page_tools import library, sent_data, title_of, tools

pages = Blueprint("learned", __name__)


@pages.get("/learned")
def overview():
    con, today = library(), date.today()
    parts = (learned.strongest(learned.from_reasons(con, today)),
             learned.strongest(learned.from_ratings(con, today, current_profiles(con))))
    titles = {book.work: title_of(book.work) for part in parts for line in part for book in line.books}
    return render_template("what_learned.html", said=parts[0], rated=parts[1], titles=titles, preferences=tools().settings.preferences,
                           file=f"{CONFIG_PATH.parent.name}\\{CONFIG_PATH.name}")


@pages.post("/learned/forget")
def forget():
    gone = learned.forget(library(), _reasons())
    return jsonify(message="Forgotten. It doesn't count for later searches any more.",
                   undo={"url": "/learned/remember", "data": {"reasons": gone}})


@pages.post("/learned/remember")
def remember():
    learned.remember(library(), _reasons())
    return jsonify(message="Undone.")


def _reasons() -> list[int]:
    reasons: list[Any] = sent_data(reasons=[])["reasons"]
    if not all(type(number) is int and 0 < number < 10**18 for number in reasons):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    return reasons
