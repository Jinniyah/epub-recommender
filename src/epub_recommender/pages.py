"""The pages that need the library: asking for books, and the results (UI-4). The security rules are in web.py."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from flask import Flask, abort, g, jsonify, render_template, request

from . import cards, chips, db, picks, rerank, search, wishes
from .common.llm import Answer
from .config import Config
from .details import COVERS
from .errors import AppError
from .wishes import NOT_SAID

AskAI = Callable[[str, str, Mapping[str, Any]], Answer]  # the instructions, the question, and the form of the answer


def add_pages(app: Flask, settings: Config, database: Path, ask_ai: AskAI, covers: Path = COVERS) -> None:

    def library() -> sqlite3.Connection:
        """One connection for each request: SQLite connections can't be shared between threads."""
        if "library" not in g:
            g.library = db.connect(database)
        return g.library

    @app.teardown_appcontext
    def close(_error: BaseException | None) -> None:
        if con := g.pop("library", None):
            con.close()

    def saved(number: int) -> int:
        if library().execute("SELECT 1 FROM search WHERE id = ?", (number,)).fetchone() is None:
            abort(404)
        return number

    @app.post("/searches")
    def start_search():
        con, sent = library(), _sent(request="", mode=NOT_SAID, format=NOT_SAID)
        choices = {name: sent[name] for name in ("mode", "format") if sent[name] != NOT_SAID}
        chips.choose({}, choices)  # refused before anything is paid for
        found = wishes.start(con, sent["request"], lambda question: ask_ai(wishes.PROMPT, question, wishes.SCHEMA), settings.llm,
                             choices.pop("mode", None))
        if choices:
            wishes.change(con, found.id, chips.choose(found.wishes, choices))
        return jsonify(go=f"/searches/{found.id}")

    @app.get("/searches/<int:number>")
    def results(number: int):
        con = library()
        asked, wanted = wishes.load(con, saved(number))
        found = search.results(con, number, settings, lambda question: ask_ai(rerank.PROMPT, question, rerank.SCHEMA))
        page = max(1, request.args.get("pages", 1, int))
        shown, more = picks.pages(con, found.picks, page)
        search.log_shown(con, number, shown, found.version)
        books = [cards.card(con, pick, picks.best_copy(con, pick.work_id, wanted, settings.app.prefer_cleaned), covers)
                 for pick in shown]
        return render_template("found.html", number=number, asked=asked, wanted=wanted, chips=chips.shown(wanted), books=books,
                               choices=chips.CHOICES, total=len(found.picks), more=more, page=page, problems=found.problems,
                               audiences=settings.preferences.audiences)

    @app.post("/searches/<int:number>/change")
    def change_search(number: int):
        con, sent = library(), _sent(take_off="", choices={})
        _asked, wanted = wishes.load(con, saved(number))
        if sent["take_off"]:
            wanted, label = chips.without(wanted, sent["take_off"])
            message = f"Took off \u201c{label}\u201d. The picks below are new."
        else:
            wanted, message = chips.choose(wanted, sent["choices"]), "The picks below are new."
        before = wishes.change(con, number, wanted)
        return jsonify(message=message, undo={"url": f"/searches/{number}/change-back", "data": {"changes": before}})

    @app.post("/searches/<int:number>/change-back")
    def change_search_back(number: int):
        wishes.change_back(library(), saved(number), _sent(changes=0)["changes"])
        return jsonify(message="Undone. These are the picks from before.")


def _sent(**defaults: Any) -> dict[str, Any]:
    """The data that came with a change. Each value must be of the same type as its default."""
    data = request.get_json(silent=True)
    values = {name: data.get(name, default) for name, default in defaults.items()} if isinstance(data, dict) else None
    if values is None or any(type(value) is not type(defaults[name]) for name, value in values.items()):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    return values
