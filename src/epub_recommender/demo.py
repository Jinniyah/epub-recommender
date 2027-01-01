"""The app with made-up books, for anyone who wants to try it (REL-5).

Everything is in a new temporary folder, which is deleted on Exit. The reader's own library, settings, database and API key
are never touched, and no AI is asked.
"""
from __future__ import annotations

import json
import math
import sqlite3
import tempfile
from collections.abc import Mapping
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from . import answers, catalog, db, elsewhere, history, logs, profiles, series, server, wish_list, wishes
from .common.llm import Answer
from .config import App, Config, Libib, Library, Llm, Preferences, Source
from .demo_books import (
    BOOKS,
    DIDNT_FIT,
    ELSEWHERE,
    ELSEWHERE_DAYS,
    NOT_FINISHED,
    READ,
    READING,
    REQUESTS,
    TBR,
    WISHED_PLACE,
    WISHES,
)
from .details import cover_path
from .errors import AppError

NO_AI = ("This demo has no AI, so it can't use your own words. The example requests on Home work, and so do the reasons you can tap"
         " and the choices above the picks.")
FORMATS = {"ebook": "epub", "audiobook": "mp3", "physical": "paperback"}
WIDTH, HEIGHT = 400, 600
# The background and the drawing of a cover, by a word in the genre. The first one that fits
LOOKS = {"cozy fantasy": ("#7a4b6e", "#f3c969"), "space": ("#1d2a5b", "#f0e6c8"), "science": ("#1f4e5f", "#bfe3e0"),
         "dystopian": ("#4a4a4a", "#e0a458"),
         "mystery": ("#3d5a45", "#f1dca7"), "thriller": ("#2b2b33", "#d1495b"), "crime": ("#2b2b33", "#d9c5a0"),
         "horror": ("#1e1e1e", "#8f2d2d"),
         "nonfiction": ("#1c5d7d", "#e8f1f2"), "romance": ("#a8455f", "#fbe3e4"), "fantasy": ("#3b3a72", "#e7c66b"),
         "": ("#7c5b3a", "#f5ead6")}


def run(open_browser: bool = True) -> None:
    """Until Exit or Ctrl+C."""
    with tempfile.TemporaryDirectory(prefix="book-demo-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        logs.start(folder / "demo.log")
        try:
            print("Making a small library of made-up books...", flush=True)
            build(folder)
            server.serve(settings(folder), folder / "demo.db", open_browser, demo_ai=no_ai)
        finally:
            logs.stop()  # Windows can't delete a folder with an open file in it
    if folder.exists():
        print(f"The demo's temporary folder couldn't be deleted. You can delete it yourself: {folder}")


def settings(folder: Path) -> Config:
    source = Source(label="Demo", path="Books", type="ebook", role="normal", collection="Demo")
    return Config(library=Library(root=str(folder)), sources=(source,), libib=Libib(), llm=Llm(), app=App(),
                  preferences=Preferences(likes=("witty banter",), turn_offs=("horror",), loved_books=("Nine Minutes to Vesperine",)))


def no_ai(_prompt: str, _question: str, _schema: Mapping[str, Any]) -> Answer:
    raise AppError(NO_AI)


def build(folder: Path) -> None:
    """The database and the covers. The books go through the same steps as after a scan."""
    db.migrate(folder / "demo.db")
    (folder / "covers").mkdir()
    with closing(db.connect(folder / "demo.db")) as con:
        with con:
            copies = [(book, _add_copy(con, book, medium)) for book in BOOKS for medium in book["media"]]
        catalog.update_works(con)
        series.place_works(con)
        works = dict(con.execute("SELECT title, id FROM work"))
        with con:
            for book in BOOKS:
                con.execute("INSERT INTO profile (work_id, data, model, prompt_version, confidence) VALUES (?, ?, 'none', ?, ?)",
                            (works[book["title"]], json.dumps(profile_of(book)), profiles.VERSION, book["profile"]["confidence"]))
                con.execute("UPDATE work SET work_type = 'collection', work_type_source = 'llm' WHERE id = ? AND ?",
                            (works[book["title"]], book["profile"]["work_type"] == "collection"))
            con.executemany("INSERT INTO search (request, interpretation) VALUES (?, ?)",
                            [(request, json.dumps({"parser": wishes.VERSION, "wishes": wishes_of(asked), "mode": None}))
                             for request, asked in REQUESTS.items()])
        _add_history(con, works, date.today())
    for book, copy in copies:
        draw_cover(book).save(cover_path(folder / "covers", copy), "JPEG", quality=85)


def profile_of(book: Mapping[str, Any]) -> profiles.Profile:
    levels = zip(profiles.SCALES, map(int, book["levels"]), strict=True)
    return book["profile"] | {"scores": {scale: {"why": "Made up for the demo.", "value": level} for scale, level in levels}}


def wishes_of(asked: Mapping[str, Any]) -> wishes.Wishes:
    return wishes.silent() | asked


def _add_copy(con: sqlite3.Connection, book: Mapping[str, Any], medium: str) -> int:
    name, number = book["series"] or (None, None)
    words = "".join(letter for letter in book["title"] if letter.isalnum() or letter == " ")
    values = {"medium": medium, "format": FORMATS[medium], "collection": "Demo", "title": book["title"], "title_source": "filename",
              "author": book["author"], "author_source": "filename", "series": name, "series_number": number,
              "series_source": "filename" if name else None, "blurb": book["description"], "blurb_source": "file",
              "path": None if medium == "physical" else f"Books/{words}{'' if medium == 'audiobook' else '.epub'}",
              "libib_id": f"demo {words}" if medium == "physical" else None}
    return con.execute(f"INSERT INTO copy ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", tuple(values.values())).lastrowid


def _add_history(con: sqlite3.Connection, works: Mapping[str, int], today: date) -> None:
    for title, (stars, days) in READ.items():
        history.change(con, works[title], "read", today - timedelta(days or 0))
        event = history.last_finish(con, works[title])["id"]
        if stars:
            history.rate(con, event, stars)
        if days is None:
            history.set_date(con, event, "", today)
    elsewhere.add(con, dict.fromkeys(elsewhere.FIELDS, "") | ELSEWHERE | {"date": str(today - timedelta(ELSEWHERE_DAYS))}, today)
    for choice, books in (("didnt_finish", NOT_FINISHED), ("reading", READING)):
        for title, days in books.items():
            history.change(con, works[title], choice, today - timedelta(days))
    for title in reversed(TBR):  # each one goes on top
        history.change(con, works[title], "tbr", today)
    search = con.execute("INSERT INTO search (request, interpretation) VALUES ('something for a long train ride', ?)",
                         (json.dumps({"parser": wishes.VERSION, "wishes": wishes.silent(), "mode": None}),)).lastrowid
    for title, (codes, days) in DIDNT_FIT.items():
        given = answers.give(con, search, works[title], Llm(), codes)
        con.execute("UPDATE feedback SET created_at = ? WHERE id = ?", (f"{today - timedelta(days)}T12:00:00Z", given.id))
    con.commit()
    for title, author in WISHES:
        wish_list.add(con, title, author, already_read=False, today=today)
    name, number = WISHED_PLACE
    [found] = con.execute("SELECT id FROM series WHERE name = ?", (name,)).fetchone()
    wish_list.add_places(con, found, [(number, None)], "Ilse Varrowgate", today)


# ---- Covers

def draw_cover(book: Mapping[str, Any]) -> Image.Image:
    """The title, the author and a simple drawing that fits the genre."""
    genre, title = book["profile"]["genre_primary"], book["title"]
    back, front = next(colors for word, colors in LOOKS.items() if word in genre)
    image = Image.new("RGB", (WIDTH, HEIGHT), back)
    draw = ImageDraw.Draw(image)
    draw.rectangle((16, 16, WIDTH - 17, HEIGHT - 17), outline=front, width=3)
    seed = sum(map(ord, title))  # so every cover is a little different, and always the same
    if "nonfiction" in genre:
        for row in range(4):
            wave = [(x, 470 + row * 26 + 9 * math.sin((x + seed + row * 40) / 22)) for x in range(20, WIDTH - 19, 4)]
            draw.line(wave, fill=front, width=5)
    elif "space" in genre or "science" in genre:
        draw.ellipse((130, 390, 270, 530), fill=front)
        draw.arc((85, 430, 315, 490), 0, 360, fill=back, width=12)
        for star in range(14):
            x, y = 34 + (seed * (star + 3)) % 330, 360 + (seed * (star + 7)) % 190
            draw.ellipse((x, y, x + 5, y + 5), fill=front)
    else:
        points = 5 + seed % 5
        for petal in range(points):
            angle = 2 * math.pi * petal / points
            x, y = 200 + 48 * math.cos(angle), 460 + 48 * math.sin(angle)
            draw.ellipse((x - 26, y - 26, x + 26, y + 26), outline=front, width=5)
        draw.ellipse((176, 436, 224, 484), fill=front)
    large, small = ImageFont.load_default(42), ImageFont.load_default(24)
    draw.multiline_text((WIDTH / 2, 50), _wrapped(draw, title, large), font=large, fill=front, anchor="ma", align="center", spacing=8)
    last, _comma, first = book["author"].partition(", ")
    draw.text((WIDTH / 2, 330), f"{first} {last}", font=small, fill=front, anchor="ma")
    return image


def _wrapped(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> str:
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and draw.textlength(longer, font) > WIDTH - 60:
            lines.append(word)
        else:
            lines[-1] = longer
    return "\n".join(lines)
