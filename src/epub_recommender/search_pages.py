"""Asking for books, the picks, and why one doesn't fit (UI-4)."""
from __future__ import annotations

from typing import Any

from flask import Blueprint, jsonify, render_template, request

from . import answers, cards, chips, enrich, history, picks, rerank, search, tastes, wishes
from .book_pages import finished, undo_answer
from .errors import AppError
from .names import natural
from .page_tools import library, saved, sent_data, title_of, tools
from .ranking import Pick
from .wishes import NOT_SAID

pages = Blueprint("search", __name__)
SERVICES = {"openai": "OpenAI", "gemini": "Google Gemini"}


def card(pick: Pick, wanted: wishes.Wishes, listed: set[int]) -> dict[str, Any]:
    con = library()
    # Every other pick is the next book to read, and its note says if one before it is missing
    hidden = bool(pick.note) or wanted["short_stories"] and picks.gives_away(
        con, pick.work_id, tastes.loved_works(con, tools().settings.preferences))
    return cards.card(con, pick, picks.best_copy(con, pick.work_id, wanted, tools().settings.app.prefer_cleaned),
                      tools().covers) | {"tbr": pick.work_id in listed, "hidden": hidden}


@pages.post("/searches")
def start_search():
    con, sent = library(), sent_data(request="", mode=NOT_SAID, format=NOT_SAID)
    choices = {name: sent[name] for name in ("mode", "format") if sent[name] != NOT_SAID}
    chips.choose({}, choices)  # refused before anything is paid for
    found = wishes.start(con, sent["request"], lambda question: tools().ask_ai(wishes.PROMPT, question, wishes.SCHEMA),
                         tools().settings.llm,
                         choices.pop("mode", None))
    if choices:
        wishes.change(con, found.id, chips.choose(found.wishes, choices))
    return jsonify(go=f"/searches/{found.id}")


@pages.get("/searches/<int:number>")
def results(number: int):
    con = library()
    asked, wanted = wishes.load(con, saved(number))
    found = search.results(con, number, tools().settings, lambda question: tools().ask_ai(rerank.PROMPT, question, rerank.SCHEMA))
    page = max(1, request.args.get("pages", 1, int))
    shown, more = picks.pages(con, found.picks, page)
    search.log_shown(con, number, shown, found.version)
    listed = set(history.tbr(con))
    books = [card(pick, wanted, listed) for pick in shown]
    start = None if shown else enrich.first_steps(con, tools().settings.llm)
    looser = None if shown or start else search.loosen(con, number, tools().settings)
    return render_template("found.html", start=start, looser=looser, number=number, asked=asked, wanted=wanted,
                           chips=chips.shown(wanted), books=books, said=answers.said(con, number),
                           choices=chips.CHOICES, total=len(found.picks), more=more, page=page, problems=found.problems,
                           audiences=tools().settings.preferences.audiences)


@pages.post("/searches/<int:number>/change")
def change_search(number: int):
    con, sent = library(), sent_data(take_off="", choices={})
    _asked, wanted = wishes.load(con, saved(number))
    if sent["take_off"]:
        wanted, label = chips.without(wanted, sent["take_off"])
        message = f"Took off \u201c{label}\u201d. The picks below are new."
    else:
        wanted, message = chips.choose(wanted, sent["choices"]), "The picks below are new."
    before = wishes.change(con, number, wanted)
    return jsonify(message=message, undo={"url": f"/searches/{number}/change-back", "data": {"changes": before}})


@pages.post("/searches/<int:number>/change-back")
def change_search_back(number: int):
    wishes.change_back(library(), saved(number), sent_data(changes=0)["changes"])
    return jsonify(message="Undone. These are the picks from before.")


@pages.get("/searches/<int:number>/books/<int:work>/doubt")
def doubt(number: int, work: int):
    """The panel that asks why a pick doesn't fit."""
    return _ask_why(saved(work, "work"), number=saved(number), outcome=request.args.get("outcome", "not_today"))


@pages.post("/searches/<int:number>/books/<int:work>/answer")
def answer(number: int, work: int):
    sent = sent_data(codes=[], words="", outcome="not_today", remember=True)
    given = _give(saved(number), saved(work, "work"), sent["codes"], sent["words"], sent["outcome"], sent["remember"])
    if sent["outcome"] == "read":
        return finished(work, answer=given.id, problem=given.problem)
    message = (f"Not today: \u201c{title_of(work)}\u201d is gone from this search." if sent["outcome"] == "not_today"
               else f"Life is too short for \u201c{title_of(work)}\u201d. It won't be suggested again.")
    return jsonify(message=f"{message} {given.problem}".strip(), undo=undo_answer(given.id), mark=True)


@pages.get("/books/<int:work>/why")
def why(work: int):
    """The same panel after "Life is too short" outside a search."""
    return _ask_why(saved(work, "work"))


@pages.post("/books/<int:work>/why")
def say_why(work: int):
    con, sent = library(), sent_data(codes=[], words="")
    given = _give(None, saved(work, "work"), sent["codes"], sent["words"], "never")
    counts = f"Saved why “{title_of(work)}” didn't fit. Your next searches take it into account."
    return jsonify(message=f"{counts if answers.has_reasons(con, given.id) else ''} {given.problem}".strip(), undo=undo_answer(given.id))


@pages.post("/answers/<int:number>/undo")
def take_back_answer(number: int):
    answers.undo(library(), saved(number, "feedback"))
    return jsonify(message="Undone.")


def _ask_why(work: int, **search: Any) -> str:
    reasons = {code: _with_natural_name(reason.label) for code, reason in answers.offered(library(), work).items()}
    return render_template("doubt.html", work=work, title=title_of(work), reasons=reasons, **search,
                           service=SERVICES[tools().settings.llm.provider], longest=answers.LONGEST_WORDS)


def _give(search: int | None, work: int, codes: list[Any], words: str, outcome: str, remember: bool = True) -> answers.Given:
    if not all(isinstance(code, str) for code in codes):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    return answers.give(library(), search, work, tools().settings.llm, codes, words, outcome, remember,
                        lambda question: tools().ask_ai(answers.PROMPT, question, answers.SCHEMA))


def _with_natural_name(label: str) -> str:
    """Such as "Not this author: Ann Doe"."""
    start, colon, name = label.partition(": ")
    return label[0].upper() + label[1:] if start != "not this author" else f"Not this author{colon}{natural(name)}"
