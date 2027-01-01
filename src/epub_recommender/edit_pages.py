"""The pages to correct a book's details and ratings (UI-12)."""
from __future__ import annotations

import sqlite3
from typing import Any

from flask import Blueprint, jsonify, render_template, request

from . import cards, edits, enrich, libib_changes, lookup, profiles, renames
from .page_tools import library, saved, sent_data, title_of, tools
from .rename_pages import names_list, waiting

pages = Blueprint("edit", __name__)
ROWS = 30  # for each "Show more"
BOOKS = 10  # with names that wait for an OK
FROM = {"filename": "From the file name.", "folder": "From the folder name.", "file": "From inside the file.", "libib": "From Libib.",
        "ai": "From the AI.", "manual": "Typed by you."}
FIELDS = {field: "" for field in ("title", "authors", "series", "number", "start", "description", *cards.SCORES)}


@pages.get("/books/<int:number>/edit")
def edit_book(number: int):
    con = library()
    work = saved(number, "work")
    details = {field: _field(con, work, field, detail) for field, detail in edits.details(con, work).items()}
    series = con.execute("SELECT s.id, s.name, s.entry_work_id AS start FROM work w JOIN series s ON s.id = w.series_id WHERE w.id = ?",
                         (work,)).fetchone()
    books = [book for book in lookup.series(con, series["id"])["books"] if book["owned"] or book["id"] == series["start"]] if series else []
    profile = lookup.current_profiles(con, work).get(work)
    return render_template("edit.html", book=cards.top(con, work, _best(con, work), tools().covers), details=details,
                           series=series, books=books,
                           scores={scale: {"name": name, "words": [profiles.level_words(scale, level) for level in range(4)]}
                                   for scale, name in cards.SCORES.items() if scale in details},
                           rating=profiles.content_rating(profile) if profile else None, longest=edits.LONGEST)


@pages.post("/books/<int:work>/edit")
def save_book(work: int):
    con, given = library(), sent_data(**FIELDS, same="")
    before = waiting(con, saved(work, "work"))
    done = edits.save(con, work, given, {"yes": True, "no": False}.get(given["same"]))
    if done.same_as:
        other = edits.details(con, done.same_as)
        return jsonify(ask=render_template("same_book.html", title=other["title"].value, author=edits.in_words(other["authors"].value)))
    page = {"go": f"/books/{work}"}
    if not done.change:
        return jsonify(page | {"message": "Nothing was different, so nothing was changed."})
    if waiting(con, work) not in ([], before):
        page = {"go": f"/books/{work}/files"}
    return jsonify(page | {"message": f"The details of “{title_of(work)}” are saved in the app.", "undo": _undo(done.change)})


@pages.post("/books/<int:work>/rating")
def rating_of(work: int):
    """The movie-style rating with these scores. Nothing is saved."""
    profile = lookup.current_profiles(library(), saved(work, "work")).get(work)
    levels = {scale: int(level) for scale, level in sent_data(**dict.fromkeys(cards.SCORES, "0")).items() if level in ("0", "1", "2", "3")}
    if profile is None:
        return jsonify(rating="")
    profiles.correct(profile, levels)
    rating = profiles.content_rating(profile)
    return jsonify(rating=rating.label, because=f"Because of {', '.join(rating.because)}." if rating.because else "")


@pages.post("/edits/<int:number>/undo")
def take_back_edit(number: int):
    edits.take_back(library(), saved(number, "event_log"))
    return jsonify(message="Undone.")


@pages.get("/changes")
def changes():
    con, most = library(), ROWS * max(1, request.args.get("pages", 1, int))
    if renames.settle(con, tools().settings):
        renames.save_list(con, names_list())
    for_libib = libib_changes.entries(con)
    found, books, names = edits.changes(con), waiting(con), max(1, request.args.get("names", 1, int))
    return render_template("changes.html", changes=found[:most], total=len(found), starts=edits.starts(con),
                           any_order=edits.any_order(con), page=most // ROWS,
                           books=books[:BOOKS * names], waiting=len(books),
                           names=names, more_names=books[BOOKS * names].work if len(books) > BOOKS * names else None,
                           csv=names_list(), renamed=renames.latest(con, BOOKS), libib=for_libib,
                           libib_fields=libib_changes.FIELDS, libib_books=sum(bool(entry.rows) for entry in for_libib.values()),
                           more=f"{found[most]['id']}-{found[most]['field']}" if len(found) > most else None)


@pages.post("/changes/libib-csv")
def save_for_libib():
    path = tools().database.with_name(libib_changes.FILE)
    books = libib_changes.save(library(), path, sent_data(first=False)["first"])
    what = f"“{books[0]}”" if len(books) == 1 else f"{len(books)} books"
    return jsonify(message=f"Saved {what} as {path.parent.name}\\{path.name}. Import the file in Libib, then look there "
                           "whether it changed the book or added a second one.", stay=True)


@pages.post("/books/<int:work>/changes/<field>/undo")
def undo_detail(work: int, field: str):
    change = edits.undo_detail(library(), saved(work, "work"), field)
    return jsonify(message=f"{edits.NAMES.get(field, 'That')} of “{title_of(work)}” is back to how it was.", undo=_undo(change))


@pages.post("/books/<int:work>/describe")
def describe_again(work: int):
    """Has the AI describe one book: one read elsewhere, or again with the description that the reader typed. This costs a little."""
    con, title = library(), title_of(saved(work, "work"))
    books, again = enrich.pending(con, work), bool(lookup.current_profiles(con, work))
    if not books:
        return jsonify(message="The AI has already described this book.")
    ask_ai = tools().ask_ai  # here, because the question is asked in another thread
    enrich.run(con, books, lambda details: ask_ai(profiles.PROMPT, details, profiles.SCHEMA), tools().settings.llm,
               lambda _done, _total: None, after="")
    return jsonify(message=f"The AI described “{title}” again. Ratings you changed yourself stay as they are." if again
                   else f"The AI described “{title}”, so how you liked it can teach the app.")


def _best(con: sqlite3.Connection, work: int) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM copy WHERE work_id = ? AND status = 'present' ORDER BY id", (work,)).fetchone()


def _field(con: sqlite3.Connection, work: int, field: str, detail: edits.Detail) -> dict[str, Any]:
    """A detail as the form shows it: as text, with its default and where that comes from."""
    def text(value: Any) -> str:
        if field == "authors":
            return edits.in_words(value)
        return "" if value is None else f"{value:g}" if field == "number" else str(value)
    source = FROM.get(detail.source or "", f"From {detail.source}." if detail.source else "Not known.")
    if detail.source == "authority":
        services = " and ".join(name for (name,) in con.execute(
            "SELECT service FROM number_suggestion WHERE work_id = ? AND accepted = 1 ORDER BY service", (work,)))
        source = f"From {services or 'an online lookup'}, and you accepted it."
    return {"value": text(detail.value), "default": text(detail.default), "source": source}


def _undo(change: int) -> dict[str, Any]:
    return {"url": f"/edits/{change}/undo", "data": {}}
