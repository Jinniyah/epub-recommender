"""Gathers what a recommendation card shows about one book (UI-4). Everything comes from the database, so it costs nothing."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path, PurePath
from typing import Any

from . import folders, lookup, profiles
from .details import cover_path
from .history import Reading
from .names import natural
from .profiles import Profile
from .ranking import ON_TBR, Pick

SCORES = {"violence": "Violence", "profanity": "Profanity", "sexual_content": "Sexual content", "romance": "Romance",
          "humor_level": "Humor"}
MEDIA = {"ebook": "ebook", "audiobook": "audiobook", "physical": "paper"}
PAGES_PER_HOUR = 40  # an ordinary reader. Only for "about 9 hours to read"
MOST_REASONS = 4


def card(con: sqlite3.Connection, pick: Pick, best: sqlite3.Row, covers: Path) -> dict[str, Any]:
    """What the top of the book page has too, and why it was picked."""
    why = pick.why[:MOST_REASONS]
    if ON_TBR in pick.why[MOST_REASONS:]:  # always said, also when other things counted for more
        why[-1] = ON_TBR
    return top(con, pick.work_id, best, covers) | {"note": pick.note, "why": why, "but": pick.but[:MOST_REASONS]}


def top(con: sqlite3.Connection, number: int, best: sqlite3.Row | None, covers: Path) -> dict[str, Any]:
    """`best` is the copy to offer, if one is owned. Its cover is shown, or that of another copy if it has none."""
    work = con.execute("""SELECT w.title, w.series_id, w.series_number, s.name AS series FROM work w
                          LEFT JOIN series s ON s.id = w.series_id WHERE w.id = ?""", (number,)).fetchone()
    copies = con.execute("SELECT id, medium, version_kind, minutes FROM copy WHERE work_id = ? AND status = 'present' ORDER BY id",
                         (number,)).fetchall()
    authors = con.execute("""SELECT p.id, p.name FROM work_author a JOIN person p ON p.id = a.person_id
                             WHERE a.work_id = ? ORDER BY a.position""", (number,)).fetchall()
    described = con.execute("""SELECT 'you' AS source, value ->> '$' AS text FROM correction WHERE work_id = ?1 AND field = 'description'
                               UNION ALL SELECT source, text FROM work_description WHERE work_id = ?1 AND text IS NOT NULL""",
                            (number,)).fetchone()
    profile = lookup.current_profiles(con, number).get(number)
    first = [best["id"]] if best else []
    return {
        "id": number, "title": work["title"], "authors": [{"id": person, "name": natural(name)} for person, name in authors],
        "cover": next((copy for copy in [*first, *(copy["id"] for copy in copies)] if cover_path(covers, copy).is_file()), 0),
        "series": _place(work), "series_id": work["series_id"],
        "owned": lookup.owned_of_series(con, work["series_id"]) if work["series_id"] else "",
        "formats": list(dict.fromkeys(format_of(copy) for copy in copies)), "size": _size(con, number, best, profile) if best else "",
        "described": described if described and described["text"] else None, "profile": about(profile) if profile else None,
    }


def about(profile: Profile) -> dict[str, Any]:
    """The profile in words. Each score has its number and its meaning, so nothing depends on color."""
    scores = [{"scale": scale, "name": name, "level": (level := profile["scores"][scale]["value"]),
               "words": profiles.level_words(scale, level)
               + (f", {profiles.pairing_label(profile)}" if scale == "romance" and level else "")}
              for scale, name in SCORES.items()]
    return {"hook": profile["hook"], "genres": [profile["genre_primary"], *profile["genre_secondary"]], "scores": scores,
            "rating": profiles.content_rating(profile), "unsure": profile["confidence"] < profiles.UNSURE}


def reading_line(reading: Reading, events: Iterable[Mapping[str, Any]]) -> str:
    """The reading status as a sentence. Empty for a book that wasn't read."""
    if reading.status == "reading":
        since = max((event["date"] for event in events if event["kind"] == "started" and event["date"]), default=None)
        return "You're reading this" + (f", since {since}." if since else ".")
    if reading.status == "read":
        return "You've read this" + (f", finished {reading.last_read}." if reading.last_read else ".")
    return "Life is too short for this one. It stays out of every search." if reading.status == "didnt_finish" else ""


def copy_line(copy: Mapping[str, Any]) -> dict[str, Any]:
    """One copy on the book page: what it is and where. Only a file that was there at the last scan can be shown."""
    present = copy["status"] == "present"
    folder = PurePath(copy["path"]).parent.parts if copy["path"] else ()
    place = ": ".join([copy["collection"], *([str(PurePath(*folder))] if folder else [])]) if copy["path"] else folders.PAPER
    return {"id": copy["id"], "kind": format_of(copy), "narrator": copy["narrator"], "shown": present and copy["path"],
            "place": place if present else f"{place} (missing at the last scan)"}


LATER = "Later in the book or series"


def in_words(profile: Profile) -> dict[str, str]:
    """Everything else the profile says, for the book page."""
    def level(scale: str) -> str:
        return f"{profile['scores'][scale]['value']} of 3: {profiles.level_words(scale, profile['scores'][scale]['value'])}"
    facts = {
        "Kind": ", ".join([profile["work_type"], profile["genre_primary"], *profile["genre_secondary"]]),
        "For": profile["audience"], "Length": profile["length"], "Tone": ", ".join(profile["tone"]), "Style": ", ".join(profile["style"]),
        "Humor": ", ".join(profile["humor_style"]), "Pace": level("pacing"), "Characters": level("characterization"),
        "Reading weight": level("reading_weight"), "Politics": level("politics"), "Emotion": level("emotional_intensity"),
        "Set in": f"{profile['world']}, {profile['era']}", "Ending": profile["ending"],
        "Content warnings": ", ".join(profile["content_warnings"]) or "none", LATER: profile["changes_over_time"],
    }
    if profile["work_type"] == "nonfiction":
        facts["About"] = ", ".join(profile["nonfiction"][part] for part in ("subject", "kind", "depth"))
    return {name: text[0].upper() + text[1:] for name, text in facts.items() if text}


def _place(work: sqlite3.Row) -> str:
    if work["series"] is None:
        return ""
    number = work["series_number"]
    return f"Book {number:g} of {work['series']}" if number is not None else f"In {work['series']}, place unknown"


def format_of(copy: Mapping[str, Any] | sqlite3.Row) -> str:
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
