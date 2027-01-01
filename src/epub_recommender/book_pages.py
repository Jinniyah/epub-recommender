"""The page of one book, its reading status and its files (UI-5, UI-6)."""
from __future__ import annotations

from datetime import date
from typing import Any

from flask import Blueprint, current_app, jsonify, render_template

from . import answers, cards, corrections, elsewhere, folders, history, lookup, mark_pages, picks, profiles, tastes
from .errors import AppError
from .page_tools import library, saved, sent_data, title_of, tools
from .wishes import NOT_SAID

pages = Blueprint("book", __name__)
NO_FILES = "The books in this demo are made up, so there are no files. With your own books, this selects the file in its folder."
OPINIONS = {5: "Loved it", 3: "Fine", 1: "Not for me"}  # stars


@pages.get("/books/<int:number>")
def book(number: int):
    con = library()
    work = saved(number, "work")
    facts, wishes_now = lookup.book(con, work), dict.fromkeys(("format", "version"), NOT_SAID)
    owned = any(copy["status"] == "present" for copy in facts["copies"])
    best = picks.best_copy(con, work, wishes_now, tools().settings.app.prefer_cleaned) if owned else None
    reading, event, profile = history.Reading(**facts["reading"]), history.last_finish(con, work), facts["profile"]
    words, later = cards.in_words(profile) if profile else {}, ""
    hidden = picks.gives_away(con, work, tastes.loved_works(con, tools().settings.preferences))
    if hidden:
        later = words.pop(cards.LATER, "")
    return render_template(
        "book.html", hidden=hidden, later=later,
        book=cards.top(con, work, best, tools().covers), now=history.choice_of(reading, work in history.tbr(con)),
        owned=owned, times=reading.times_read,
        line=cards.reading_line(reading, facts["reading_events"]), event=event, opinions=OPINIONS, today=date.today().isoformat(),
        since=0, answer=0, here=True, copies=[cards.copy_line(copy) for copy in facts["copies"]],
        found_in=[copy["title"] or copy["path"] for copy in facts["found_in"] if copy["status"] == "present"],
        words=words, made=profile and profile["created_at"][:10],
        changed=bool(corrections.of(con, work)), elsewhere=elsewhere.about(con, work), ask_again=lookup.described_before_change(con, work),
        sure="sure" if profile and profile["confidence"] >= profiles.UNSURE else "not sure")


@pages.post("/books/<int:work>/status")
def change_status(work: int):
    """Start reading, Read it and Life is too short, on a card, on the book page and in every dropdown."""
    con, sent = library(), sent_data(status="", here=False)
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
    if sent["status"] == "reading":
        done["more"] = mark_pages.offer(con, work)
    elif now.status == "didnt_finish" and not picked_in() and answers.offered(con, work):  # in a search, its panel asks that
        done["more"] = render_template("say_why.html", work=work)
    if sent["status"] in ("reading", "tbr") and not sent["here"]:  # a card stays where it is, and only its buttons change
        pick = {"id": work, "started": number if sent["status"] == "reading" else 0, "tbr": sent["status"] == "tbr"}
        done["swap"] = {f"actions-{work}": render_template("actions.html", book=pick, number=picked_in())}
    return jsonify(done)


@pages.post("/changes/<int:number>/undo")
def take_back(number: int):
    history.take_back(library(), saved(number, "event_log"))
    return jsonify(message="Undone.")


@pages.post("/books/<int:work>/show")
def show_in_folder(work: int):
    copies = folders.digital_copies(library(), saved(work, "work"))
    if not copies:
        return jsonify(message=folders.PAPER, stay=True)
    if len(copies) > 1:
        return jsonify(message=f"Which copy of \u201c{title_of(work)}\u201d?", stay=True,
                       more=render_template("which_copy.html", copies=[(copy, cards.format_of(copy)) for copy in copies]))
    return shown_in_folder(copies[0]["id"])


@pages.post("/copies/<int:copy>/show")
def show_copy(copy: int):
    return shown_in_folder(saved(copy, "copy"))


def shown_in_folder(copy: int):
    if current_app.config.get("DEMO"):
        return jsonify(message=NO_FILES, stay=True)
    folders.show(library(), copy, tools().settings)
    return jsonify(message="The file is selected in its folder. If you don't see the window, look on the taskbar.", stay=True)


def picked_in() -> int | None:
    """The search that the book was picked in, if the change came from one."""
    number = sent_data(search=0)["search"]
    return saved(number) if number else None


@pages.post("/readings/<int:event>/rating")
def rate(event: int):
    sent = sent_data(rating=0, here=False, since=0, answer=0)
    if sent["rating"] not in OPINIONS:
        raise AppError("Choose one of the answers.")
    change = history.rate(library(), saved(event, "reading_event"), sent["rating"], sent["since"])
    return finished(book_of(event), change, sent["here"], sent["answer"], corrected="How you liked")


@pages.post("/readings/<int:event>/date")
def set_date(event: int):
    sent = sent_data(date="", here=False, since=0, answer=0)
    change = history.set_date(library(), saved(event, "reading_event"), sent["date"], date.today(), sent["since"])
    return finished(book_of(event), change, sent["here"], sent["answer"], corrected="The date of")


def book_of(event: int) -> int:
    return library().execute("SELECT work_id FROM reading_event WHERE id = ?", (event,)).fetchone()[0]


def finished(work: int, change: int = 0, here: bool = False, answer: int = 0, problem: str = "", corrected: str = ""):
    """What the message bar shows after Read it: how it was, when, and the next book after a loved one.

    The book page has the first two itself (`here`). `answer` is what was said in a search that made it read, so Undo takes
    back that answer too. `corrected` is what was changed about a book that was marked before.
    """
    con = library()
    row = history.last_finish(con, work)
    following = picks.next_owned(con, work, tastes.loved_works(con, tools().settings.preferences))
    offer = {"id": following[0], "title": title_of(following[0]), "note": following[1], "any_order": work in picks.any_order(con),
             "tbr": following[0] in history.tbr(con)} if row["rating"] == history.LOVED and following else None
    more = "" if here else render_template("read_it.html", event=row, opinions=OPINIONS, today=date.today().isoformat(),
                                           since=change, answer=answer,
                                              here=False)
    said = f"{corrected} “{title_of(work)}” is saved." if corrected and here else f"Marked “{title_of(work)}” as read. {problem}".strip()
    return jsonify(message=said, mark=True,
                   undo=undo_answer(answer) if answer else _undo(change),
                   more=more + mark_pages.offer(con, work) + (render_template("next.html", offer=offer) if offer else ""))


def _undo(change: int) -> dict[str, Any]:
    return {"url": f"/changes/{change}/undo", "data": {}}


def undo_answer(answer: int) -> dict[str, Any]:
    return {"url": f"/answers/{answer}/undo", "data": {}}
