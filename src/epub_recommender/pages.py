"""The pages that need the library: asking for books, and the results (UI-4). The security rules are in web.py."""
from __future__ import annotations

import random
import re
import sqlite3
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from flask import Flask, abort, g, jsonify, render_template, request

from . import (
    answers,
    cards,
    chips,
    corrections,
    daily,
    db,
    finding,
    folders,
    history,
    lookup,
    ordering,
    picks,
    profiles,
    rerank,
    search,
    wish_list,
    wishes,
)
from .common.llm import Answer
from .config import Config
from .details import COVERS
from .edit_pages import add_edit_pages
from .errors import AppError
from .names import natural
from .ranking import Pick
from .wish_pages import add_wish_pages
from .wishes import NOT_SAID

SERVICES = {"openai": "OpenAI", "gemini": "Google Gemini"}
IDEAS = ("a cozy fantasy with a lot of humor, an easy read", "a fast space adventure, nothing above PG-13",
         "a true story about the sea", "something sad with a hopeful end, on audio")
LISTS = {"/lookup": "your search", "/tbr": "your TBR list", "/wish-list": "your wish list", "/missing": "your missing books", "/changes": "your changes"}  # pages without a name of their own
OPINIONS = {5: "Loved it", 3: "Fine", 1: "Not for me"}  # stars
NO_FILES = "The books in this demo are made up, so there are no files. With your own books, this selects the file in its folder."
AskAI = Callable[[str, str, Mapping[str, Any]], Answer]  # the instructions, the question, and the form of the answer


def add_pages(app: Flask, settings: Config, database: Path, ask_ai: AskAI, covers: Path = COVERS, wish_csv: Path = wish_list.CSV) -> None:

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

    app.jinja_env.globals["STATUSES"] = history.CHOICES

    @app.context_processor
    def ways_back():
        return {"back": back}

    def back() -> dict[str, str] | None:
        """The page of the app that the reader came from, unless it's Home, which every page has a button for."""
        came = urlsplit(request.referrer or "")
        page = re.fullmatch(r"/(searches|books|series|authors)/(\d{1,18})", came.path)
        if came.netloc != request.host or came.path == request.path or not (page or came.path in LISTS):
            return None
        names = {"searches": "SELECT 'your picks' FROM search WHERE id = ?", "books": "SELECT title FROM work WHERE id = ?",
                 "series": "SELECT name FROM series WHERE id = ?", "authors": "SELECT name FROM person WHERE id = ?"}
        name = library().execute(names[page[1]], (int(page[2]),)).fetchone() if page else (LISTS[came.path],)
        if name is None:
            return None
        return {"url": came.path + (f"?{came.query}" if came.query else ""), "name": natural(name[0]) if page and page[1] == "authors" else name[0]}

    def title_of(work: int) -> str:
        return library().execute("SELECT title FROM work WHERE id = ?", (work,)).fetchone()[0]

    @app.get("/")
    def home():
        con, now = library(), history.in_progress(library())
        reading = [book | {"since": now[book["id"]], "digital": bool(folders.digital_copies(con, book["id"]))}
                   for book in finding.rows(con, lookup.books(con, list(now)), covers)]
        listed = set(history.tbr(con))
        slots = [{"number": number, "name": slot.name, "others": slot.others, "known": bool(daily.genres(slot.name)),
                  "book": slot.pick and card(slot.pick, wishes.silent(), listed)}
                 for number, slot in enumerate(daily.today(con, settings, date.today(), random.Random()))]
        return render_template("home.html", reading=reading, ideas=IDEAS, slots=slots, arrived=len(wish_list.arrived(con)))

    def card(pick: Pick, wanted: wishes.Wishes, listed: set[int]) -> dict[str, Any]:
        con = library()
        return cards.card(con, pick, picks.best_copy(con, pick.work_id, wanted, settings.app.prefer_cleaned), covers) | {"tbr": pick.work_id in listed}

    @app.post("/daily/another")
    def other_daily_picks():
        """Another pick in one slot, or in all of them."""
        slot = _sent(slot="")["slot"]
        before = daily.another(library(), settings, [slot] if slot else settings.app.daily_picks, date.today(), random.Random())
        return jsonify(message="Here is another book." if slot else "Here are other books.", mark=True,
                       undo={"url": "/daily/back", "data": {"before": before}})

    @app.post("/daily/back")
    def daily_picks_back():
        daily.back(library(), _sent(before=0)["before"], date.today())
        return jsonify(message="Undone. These are the picks from before.")

    @app.post("/reading/<int:work>/place")
    def move_book(work: int):
        """Another place in the list of books in progress."""
        return move(ordering.READING, list(history.in_progress(library())), work)

    @app.get("/tbr")
    def tbr():
        con = library()
        return render_template("tbr.html", books=finding.rows(con, lookup.books(con, history.tbr(con)), covers))

    @app.post("/tbr/<int:work>/place")
    def move_tbr(work: int):
        return move(ordering.TBR, history.tbr(library()), work)

    def move(name: str, now: list[int], work: int):
        con, place = library(), _sent(place=0)["place"]
        if work not in now or not 1 <= place <= len(now):
            raise AppError("That list has changed. Refresh the page and try again.")
        with con:
            ordering.move(con, name, now, work, place)
        return jsonify(message=f"“{title_of(work)}” is now number {place} of {len(now)}.")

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
        listed = set(history.tbr(con))
        books = [card(pick, wanted, listed) for pick in shown]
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

    finding.add_finding_pages(app, library, saved, _sent, covers)
    add_edit_pages(app, settings, library, saved, _sent, ask_ai, covers)
    add_wish_pages(app, library, saved, _sent, wish_csv)

    @app.get("/books/<int:number>")
    def book(number: int):
        con = library()
        work = saved(number, "work")
        facts, wishes_now = lookup.book(con, work), dict.fromkeys(("format", "version"), NOT_SAID)
        owned = any(copy["status"] == "present" for copy in facts["copies"])
        best = picks.best_copy(con, work, wishes_now, settings.app.prefer_cleaned) if owned else None
        reading, event, profile = history.Reading(**facts["reading"]), history.last_finish(con, work), facts["profile"]
        return render_template(
            "book.html", book=cards.top(con, work, best, covers), now=history.choice_of(reading, work in history.tbr(con)), owned=owned, times=reading.times_read,
            line=cards.reading_line(reading, facts["reading_events"]), event=event, opinions=OPINIONS, today=date.today().isoformat(),
            since=0, answer=0, here=True, copies=[cards.copy_line(copy) for copy in facts["copies"]],
            found_in=[copy["title"] or copy["path"] for copy in facts["found_in"] if copy["status"] == "present"],
            words=cards.in_words(profile) if profile else None, made=profile and profile["created_at"][:10],
            changed=bool(corrections.of(con, work)), ask_again=lookup.described_before_change(con, work),
            sure="sure" if profile and profile["confidence"] >= profiles.UNSURE else "not sure")

    @app.post("/books/<int:work>/status")
    def change_status(work: int):
        """Start reading, Read it and Life is too short, on a card, on the book page and in every dropdown."""
        con, sent = library(), _sent(status="", here=False)
        listed = work in history.tbr(con)
        number = history.change(con, saved(work, "work"), sent["status"], date.today(), picked_in())
        now, title = history.readings(con).get(work, history.Reading()), title_of(work)
        if sent["status"] in ("read", "loved"):
            return finished(work, number, sent["here"])
        if now.status == "read":
            message = f"You read “{title}” before, so it still counts as read."
        elif sent["status"] == "tbr":
            message = f"“{title}” is on top of your TBR list."
        elif sent["status"] == "unread" and listed:
            message = f"“{title}” is off your TBR list."
        else:
            message = {"reading": f"Started “{title}”.", "unread": f"“{title}” is marked as not read.",
                       "didnt_finish": f"Life is too short for “{title}”. It won't be suggested again."}[now.status]
        done = {"message": message, "undo": _undo(number), "mark": True}
        if sent["status"] in ("reading", "tbr") and not sent["here"]:  # a card stays where it is, and only its buttons change
            pick = {"id": work, "started": number if sent["status"] == "reading" else 0, "tbr": sent["status"] == "tbr"}
            done["swap"] = {f"actions-{work}": render_template("actions.html", book=pick, number=picked_in())}
        return jsonify(done)

    @app.post("/changes/<int:number>/undo")
    def take_back(number: int):
        history.take_back(library(), saved(number, "event_log"))
        return jsonify(message="Undone.")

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
        if app.config.get("DEMO"):
            return jsonify(message=NO_FILES, stay=True)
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
            return finished(work, answer=given.id, problem=given.problem)
        message = (f"Not today: \u201c{title_of(work)}\u201d is gone from this search." if sent["outcome"] == "not_today"
                   else f"Life is too short for \u201c{title_of(work)}\u201d. It won't be suggested again.")
        return jsonify(message=f"{message} {given.problem}".strip(), undo=_undo_answer(given.id), mark=True)

    @app.post("/answers/<int:number>/undo")
    def take_back_answer(number: int):
        answers.undo(library(), saved(number, "feedback"))
        return jsonify(message="Undone.")

    @app.post("/readings/<int:event>/rating")
    def rate(event: int):
        sent = _sent(rating=0, here=False, since=0, answer=0)
        if sent["rating"] not in OPINIONS:
            raise AppError("Choose one of the answers.")
        change = history.rate(library(), saved(event, "reading_event"), sent["rating"], sent["since"])
        return finished(book_of(event), change, sent["here"], sent["answer"])

    @app.post("/readings/<int:event>/date")
    def set_date(event: int):
        sent = _sent(date="", here=False, since=0, answer=0)
        change = history.set_date(library(), saved(event, "reading_event"), sent["date"], date.today(), sent["since"])
        return finished(book_of(event), change, sent["here"], sent["answer"])

    def book_of(event: int) -> int:
        return library().execute("SELECT work_id FROM reading_event WHERE id = ?", (event,)).fetchone()[0]

    def finished(work: int, change: int = 0, here: bool = False, answer: int = 0, problem: str = ""):
        """What the message bar shows after Read it: how it was, when, and the next book after a loved one.

        The book page has the first two itself (`here`). `answer` is what was said in a search that made it read, so Undo takes
        back that answer too.
        """
        con = library()
        row, following = history.last_finish(con, work), picks.next_owned(con, work)
        offer = {"id": following[0], "title": title_of(following[0]), "note": following[1], "tbr": following[0] in history.tbr(con)} if row["rating"] == history.LOVED and following else None
        more = "" if here else render_template("read_it.html", event=row, opinions=OPINIONS, today=date.today().isoformat(), since=change, answer=answer,
                                                  here=False)
        return jsonify(message=f"Marked “{title_of(work)}” as read. {problem}".strip(), mark=True,
                       undo=_undo_answer(answer) if answer else _undo(change),
                       more=more + (render_template("next.html", offer=offer) if offer else ""))


def _undo(change: int) -> dict[str, Any]:
    return {"url": f"/changes/{change}/undo", "data": {}}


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
