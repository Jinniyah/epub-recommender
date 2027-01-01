"""Puts all pages that need the library into the app. The security rules are in web.py."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, request

from . import (
    book_pages,
    edit_pages,
    elsewhere_pages,
    finding,
    history,
    home_pages,
    learned_pages,
    mark_pages,
    reading_pages,
    rename_pages,
    search_pages,
    series_pages,
    wish_list,
    wish_pages,
)
from .config import Config
from .details import COVERS
from .names import natural
from .page_tools import AskAI, Tools, close_library, library

LISTS = {"/lookup": "your search", "/tbr": "your TBR list", "/wish-list": "your wish list", "/missing": "your missing books",
         "/changes": "your changes", "/series": "your series", "/my-reading": "your reading",
         "/learned": "what the app has learned"}  # pages without a name of their own


def add_pages(app: Flask, settings: Config, database: Path, ask_ai: AskAI, covers: Path = COVERS, wish_csv: Path = wish_list.CSV) -> None:
    app.extensions["tools"] = Tools(settings, database, ask_ai, covers, wish_csv)
    app.teardown_appcontext(close_library)
    app.jinja_env.globals["STATUSES"] = history.CHOICES
    app.context_processor(lambda: {"back": back})
    for part in (home_pages, search_pages, book_pages, finding, edit_pages, rename_pages, wish_pages, mark_pages, learned_pages,
                 reading_pages, elsewhere_pages, series_pages):
        app.register_blueprint(part.pages)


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
    return {"url": came.path + (f"?{came.query}" if came.query else ""),
            "name": natural(name[0]) if page and page[1] == "authors" else name[0]}
