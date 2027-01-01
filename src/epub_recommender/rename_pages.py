"""The pages to rename files after a correction (CAT-6). Files are always chosen by book, never by a path from the page."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from flask import Blueprint, current_app, jsonify, redirect, render_template, request

from . import renames
from .errors import AppError
from .page_tools import library, saved, sent_data, title_of, tools

pages = Blueprint("rename", __name__)
NOT_LISTED = f" The list {renames.FILE} is open in another program. Close it, and the next rename brings it up to date."


def waiting(con: sqlite3.Connection, work: int | None = None) -> list[renames.Waiting]:
    """Nothing in the demo, because its books have no files."""
    return [] if current_app.config.get("DEMO") else renames.waiting(con, work)


def names_list() -> Path:
    return tools().database.with_name(renames.FILE)


@pages.get("/books/<int:work>/files")
def ask(work: int):
    """After saving the details: every file with its old and new name."""
    found = waiting(library(), saved(work, "work"))
    if not found:
        return redirect(f"/books/{work}")
    return render_template("files.html", book=found[0])


@pages.post("/books/<int:work>/rename")
def rename(work: int):
    """`names` is what the reader said OK to. `here`: in the list on Your changes."""
    con, sent = library(), sent_data(names={}, here=False, after=0)
    done = renames.rename(con, tools().settings, saved(work, "work"), sent["names"], sent["after"])
    listed = renames.save_list(con, names_list())
    if not sent["here"]:
        return jsonify(go=f"/renames/{done.number}")
    message = (f"Renamed for “{title_of(work)}”: {renames.in_words(done.renamed)}." if done.renamed
               else f"Nothing was renamed for “{title_of(work)}”.")
    skipped = "".join(f" Skipped: the {what}, because {problem}." for what, problem in done.skipped)
    return jsonify(message=message + skipped + ("" if listed else NOT_LISTED), undo=_undo(done.number) if done.renamed else None)


@pages.get("/renames/<int:number>")
def result(number: int):
    con = library()
    done = renames.done(con, saved(number, "event_log"))
    [work] = con.execute("SELECT work_id FROM event_log WHERE id = ?", (number,)).fetchone()
    if work is None:
        raise AppError("That book isn't in the app any more.")
    left = [file for book in waiting(con, work) for file in book.files]
    return render_template("renamed.html", number=number, work=work, title=title_of(work),
                           renamed=renames.in_words(done.renamed), total=len(done.renamed),
                           skipped=done.skipped, left={str(file.copy): file.new for file in left},
                           finished=not done.skipped or request.args.get("done") == "1",
                           csv=names_list(), listed=renames.save_list(con, names_list()) if done.renamed else True)


@pages.post("/renames/<int:number>/undo")
def take_back(number: int):
    con, go = library(), sent_data(go=False)["go"]
    problems = renames.undo(con, tools().settings, saved(number, "event_log"))
    end = "" if renames.save_list(con, names_list()) else NOT_LISTED
    if not problems:
        [work] = con.execute("SELECT work_id FROM event_log WHERE id = ?", (number,)).fetchone()
        return jsonify({"message": "The old file names are back." + end} | ({"go": f"/books/{work}/files"} if go and work else {}))
    return jsonify(message=f"{'One file keeps its' if len(problems) == 1 else f'{len(problems)} files keep their'} new name,"
                           f" because {problems[0]}.{end}")


@pages.post("/books/<int:work>/keep-names")
def keep(work: int):
    kept = renames.keep(library(), saved(work, "work"))
    return jsonify(message=f"The files of “{title_of(work)}” keep their names.",
                   undo={"url": "/kept-names/undo", "data": {"copies": kept}})


@pages.post("/kept-names/undo")
def ask_again():
    kept = sent_data(copies=[])["copies"]
    if not all(type(copy) is int for copy in kept):
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    renames.ask_again(library(), kept)
    return jsonify(message="Undone.")


def _undo(number: int) -> dict[str, Any]:
    return {"url": f"/renames/{number}/undo", "data": {}}
