"""The pages that need the library: asking for books, and the results (UI-4). The security rules are in web.py."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

from flask import Flask, abort, g, jsonify, render_template, request

from . import answers, cards, chips, db, folders, history, picks, rerank, search, wishes
from .common.llm import Answer
from .config import Config
from .details import COVERS
from .errors import AppError
from .names import natural
from .wishes import NOT_SAID

SERVICES = {"openai": "OpenAI", "gemini": "Google Gemini"}
OPINIONS = {5: "Loved it", 3: "Fine", 1: "Not for me"}  # stars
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

    def saved(number: int, table: str = "search") -> int:
        """The ID, if there is such a row. `table` is always a fixed name."""
        if library().execute(f"SELECT 1 FROM {table} WHERE id = ?", (number,)).fetchone() is None:
            abort(404)
        return number

    def title_of(work: int) -> str:
        return library().execute("SELECT title FROM work WHERE id = ?", (work,)).fetchone()[0]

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
        return render_template("found.html", number=number, asked=asked, wanted=wanted, chips=chips.shown(wanted), books=books, said=answers.said(con, number),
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

    def picked_in() -> int | None:
        """The search that the book was picked in, if the change came from one."""
        number = _sent(search=0)["search"]
        return saved(number) if number else None

    @app.post("/books/<int:work>/start")
    def start_reading(work: int):
        event = history.start(library(), saved(work, "work"), date.today(), picked_in())
        return jsonify(message=f"Started \u201c{title_of(work)}\u201d.", undo=_undo(event),
                       swap={f"actions-{work}": render_template("actions.html", book={"id": work, "started": event})})

    @app.post("/books/<int:work>/finish")
    def read_it(work: int):
        return finished(history.finish(library(), saved(work, "work"), date.today(), picked_in()))

    @app.post("/books/<int:work>/give-up")
    def life_is_too_short(work: int):
        event = history.give_up(library(), saved(work, "work"), date.today(), picked_in())
        return jsonify(message=f"Life is too short for \u201c{title_of(work)}\u201d. It won't be suggested again.", undo=_undo(event), mark=True)

    @app.post("/books/<int:work>/show")
    def show_in_folder(work: int):
        copies = folders.digital_copies(library(), saved(work, "work"))
        if not copies:
            return jsonify(message=folders.PAPER, stay=True)
        if len(copies) > 1:
            return jsonify(message=f"Which copy of \u201c{title_of(work)}\u201d?", stay=True,
                           more=render_template("which_copy.html", copies=[(copy, cards.format_of(copy)) for copy in copies]))
        return shown_in_folder(copies[0]["id"])

    @app.post("/copies/<int:copy>/show")
    def show_copy(copy: int):
        return shown_in_folder(saved(copy, "copy"))

    def shown_in_folder(copy: int):
        folders.show(library(), copy, settings)
        return jsonify(message="The file is selected in its folder. If you don't see the window, look on the taskbar.", stay=True)

    @app.get("/searches/<int:number>/books/<int:work>/doubt")
    def doubt(number: int, work: int):
        """The panel that asks why a pick doesn't fit."""
        con, outcome = library(), request.args.get("outcome", "not_today")
        reasons = {code: _with_natural_name(reason.label) for code, reason in answers.offered(con, saved(work, "work")).items()}
        return render_template("doubt.html", number=saved(number), work=work, title=title_of(work), reasons=reasons, outcome=outcome,
                               service=SERVICES[settings.llm.provider], longest=answers.LONGEST_WORDS)

    @app.post("/searches/<int:number>/books/<int:work>/answer")
    def answer(number: int, work: int):
        con, sent = library(), _sent(codes=[], words="", outcome="not_today", remember=True)
        if not all(isinstance(code, str) for code in sent["codes"]):
            raise AppError("The app didn't understand that. Refresh the page and try again.")
        given = answers.give(con, saved(number), saved(work, "work"), settings.llm, sent["codes"], sent["words"], sent["outcome"],
                             sent["remember"], lambda question: ask_ai(answers.PROMPT, question, answers.SCHEMA))
        if sent["outcome"] == "read":
            return finished(answers.event_of(con, given.id), given.problem)
        message = (f"Not today: \u201c{title_of(work)}\u201d is gone from this search." if sent["outcome"] == "not_today"
                   else f"Life is too short for \u201c{title_of(work)}\u201d. It won't be suggested again.")
        return jsonify(message=f"{message} {given.problem}".strip(), undo=_undo_answer(given.id), mark=True)

    @app.post("/answers/<int:number>/undo")
    def take_back_answer(number: int):
        answers.undo(library(), saved(number, "feedback"))
        return jsonify(message="Undone.")

    @app.post("/readings/<int:event>/rating")
    def rate(event: int):
        rating = _sent(rating=0)["rating"]
        if rating not in OPINIONS:
            raise AppError("Choose one of the answers.")
        history.rate(library(), event, rating)
        return finished(event)

    @app.post("/readings/<int:event>/date")
    def set_date(event: int):
        history.set_date(library(), event, _sent(date="")["date"], date.today())
        return finished(event)

    @app.post("/readings/<int:event>/undo")
    def take_back(event: int):
        history.take_back(library(), event)
        return jsonify(message="Undone.")

    def finished(event: int, problem: str = ""):
        """What the message bar shows after Read it: how it was, when, and the next book after a loved one."""
        con = library()
        row = con.execute("SELECT id, work_id, date, rating FROM reading_event WHERE id = ?", (event,)).fetchone()
        loved, following = row["rating"] == 5, picks.next_owned(con, row["work_id"])
        offer = {"id": following[0], "title": title_of(following[0]), "note": following[1]} if loved and following else None
        answered = answers.of_event(con, event)
        return jsonify(message=f"Marked \u201c{title_of(row['work_id'])}\u201d as read. {problem}".strip(), mark=True,
                       undo=_undo_answer(answered) if answered else _undo(event),
                       more=render_template("read_it.html", event=row, opinions=OPINIONS, today=date.today().isoformat(), offer=offer))


def _undo(event: int) -> dict[str, Any]:
    return {"url": f"/readings/{event}/undo", "data": {}}


def _undo_answer(answer: int) -> dict[str, Any]:
    return {"url": f"/answers/{answer}/undo", "data": {}}


def _with_natural_name(label: str) -> str:
    """Such as "Not this author: Ann Doe"."""
    start, colon, name = label.partition(": ")
    return label[0].upper() + label[1:] if start != "not this author" else f"Not this author{colon}{natural(name)}"


def _sent(**defaults: Any) -> dict[str, Any]:
    """The data that came with a change. Each value must be of the same type as its default."""
    data = request.get_json(silent=True)
    values = {name: data.get(name, default) for name, default in defaults.items()} if isinstance(data, dict) else None
    if values is None or any(type(value) is not type(defaults[name]) for name, value in values.items()):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    return values
