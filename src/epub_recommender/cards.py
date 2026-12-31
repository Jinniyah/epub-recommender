"""Gathers what a recommendation card shows about one book (UI-4). Everything comes from the database, so it costs nothing."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from . import lookup, profiles
from .details import cover_path
from .names import natural
from .profiles import Profile
from .ranking import Pick

SCORES = {"violence": "Violence", "profanity": "Profanity", "sexual_content": "Sexual content", "romance": "Romance",
          "humor_level": "Humor"}
MEDIA = {"ebook": "ebook", "audiobook": "audiobook", "physical": "paper"}
PAGES_PER_HOUR = 40  # an ordinary reader. Only for "about 9 hours to read"
MOST_REASONS = 4


def card(con: sqlite3.Connection, pick: Pick, best: sqlite3.Row, covers: Path) -> dict[str, Any]:
    """`best` is the copy to offer. Its cover is shown, or that of another copy if it has none."""
    work = con.execute("""SELECT w.title, w.series_id, w.series_number, s.name AS series FROM work w
                          LEFT JOIN series s ON s.id = w.series_id WHERE w.id = ?""", (pick.work_id,)).fetchone()
    copies = con.execute("SELECT id, medium, version_kind, minutes FROM copy WHERE work_id = ? AND status = 'present' ORDER BY id",
                         (pick.work_id,)).fetchall()
    authors = con.execute("""SELECT p.name FROM work_author a JOIN person p ON p.id = a.person_id
                             WHERE a.work_id = ? ORDER BY a.position""", (pick.work_id,)).fetchall()
    described = con.execute("SELECT source, text FROM work_description WHERE work_id = ? AND text IS NOT NULL",
                            (pick.work_id,)).fetchone()
    profile = lookup.current_profiles(con, pick.work_id).get(pick.work_id)
    return {
        "id": pick.work_id, "title": work["title"], "authors": " and ".join(natural(name) for (name,) in authors),
        "cover": next((copy for copy in [best["id"], *(copy["id"] for copy in copies)] if cover_path(covers, copy).is_file()),
                      best["id"]),
        "series": _place(work), "owned": lookup.owned_of_series(con, work["series_id"]) if work["series_id"] else "",
        "note": pick.note, "why": pick.why[:MOST_REASONS], "but": pick.but[:MOST_REASONS],
        "formats": list(dict.fromkeys(format_of(copy) for copy in copies)), "size": _size(con, pick.work_id, best, profile),
        "described": described, "profile": about(profile) if profile else None,
    }


def about(profile: Profile) -> dict[str, Any]:
    """The profile in words. Each score has its number and its meaning, so nothing depends on color."""
    scores = [{"scale": scale, "name": name, "level": (level := profile["scores"][scale]["value"]),
               "words": profiles.level_words(scale, level)
               + (f", {profiles.pairing_label(profile)}" if scale == "romance" and level else "")}
              for scale, name in SCORES.items()]
    return {"hook": profile["hook"], "genres": [profile["genre_primary"], *profile["genre_secondary"]], "scores": scores,
            "rating": profiles.content_rating(profile), "unsure": profile["confidence"] < profiles.UNSURE}


def _place(work: sqlite3.Row) -> str:
    if work["series"] is None:
        return ""
    number = work["series_number"]
    return f"Book {number:g} of {work['series']}" if number is not None else f"In {work['series']}, place unknown"


def format_of(copy: sqlite3.Row) -> str:
    kind = "" if copy["version_kind"] == "original" else copy["version_kind"] + " "
    return (kind + MEDIA[copy["medium"]]).capitalize()


def _size(con: sqlite3.Connection, work: int, best: sqlite3.Row, profile: Profile | None) -> str:
    """How long the offered copy takes, from the best source there is."""
    if best["minutes"]:
        return f"About {_hours(best['minutes'] / 60)} to listen"
    pages = con.execute("SELECT max(CAST(data->>'length' AS INTEGER)) FROM libib_row WHERE work_id = ?", (work,)).fetchone()[0]
    if pages and best["medium"] != "audiobook":
        return f"{pages} pages, about {_hours(pages / PAGES_PER_HOUR)} to read"
    return f"Length: {profile['length']}" if profile else ""


def _hours(hours: float) -> str:
    whole = max(1, round(hours))
    return f"{whole} hour" + ("s" if whole > 1 else "")
