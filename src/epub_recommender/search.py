"""Runs a whole search: filters, scoring, the optional AI order, and the right book of each series (ADR-007)."""
from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date
from typing import NamedTuple

from . import answers, chips, filters, history, learned, picks, ranking, rerank, tastes, wishes
from .config import Config
from .errors import AppError
from .lookup import current_profiles
from .profiles import RATINGS
from .ranking import Pick
from .spending import Ask
from .wishes import NOT_SAID, Wishes

LIMITS = (("format", "in another format", "Any format"), ("version", "if any copy will do", "Any copy"),
          ("mode", "if new books and the next in a series are both fine", "Show either"))


class Results(NamedTuple):
    picks: list[Pick]  # every book that may be shown, best first. `picks.fill` takes the ones to show
    left_out: Counter[str]  # owned books that may not, counted by reason
    problems: list[str]  # for the reader
    version: str  # of the scoring, to log with every pick that is shown


def results(con: sqlite3.Connection, search: int, settings: Config, ask: Ask | None = None,
            today: date | None = None, instead: Wishes | None = None) -> Results:
    """The results of a saved search, after what the reader said about earlier picks, here and in other searches.

    `ask` is for the AI order, and only used if the reader turned that on. `instead`: what if these were the wishes?
    """
    request, wanted = wishes.load(con, search)
    wanted = instead or wanted
    known, today = current_profiles(con), today or date.today()
    standing = tastes.read(con, settings.preferences, known)
    adjustments = [*standing.adjustments, *learned.adjustments(con, search, today, known), *answers.adjustments(con, search)]
    choice = filters.choose(con, wanted, settings.preferences, known)
    books = answers.with_authors(con, choice.profiles)
    recent = _momentum(con, today) if wanted["mode"] == "continue" else {}
    first = history.tbr(con)
    listed = {work: 1 - place / (2 * len(first)) for place, work in enumerate(first)}  # the last one still gets half
    ranked = ranking.rank(books, wanted, adjustments, standing.loved, recent, listed)
    loved = {work for works in tastes.find_loved(con, settings.preferences).values() for work in works}
    gone = answers.gone(con, search)
    found = [pick for pick in picks.in_reading_order(con, ranked, wanted, loved) if pick.work_id not in gone]
    problems, version = list(standing.problems), ranking.VERSION
    if settings.llm.rerank and ask and len(found) > 1:
        try:
            order = rerank.best_first(con, search, request, found, choice.profiles, ask, settings.llm)
        except AppError as error:
            problems.append(str(error))  # the scored order is good enough to go on with
        else:
            found = rerank.reorder(found, order, ranking.disliked(books, wanted, adjustments))
            version += f"+ai{rerank.VERSION}"
    return Results(found, choice.left_out, problems, version)


class Looser(NamedTuple):
    books: int
    how: str  # after "3 books fit"
    button: str
    send: dict[str, object]  # the change to this search


def loosen(con: sqlite3.Connection, search: int, settings: Config) -> Looser | None:
    """When nothing fits: the first single limit that brings books when it's let go. Everything else only moves a book up or down."""
    _request, wanted = wishes.load(con, search)
    highest = settings.preferences.highest_rating if wanted["highest_rating"] == NOT_SAID else wanted["highest_rating"]
    ways = [(f"if you allow {rating}", f"Allow {rating}", {"choices": {"highest_rating": rating}})
            for rating in RATINGS[RATINGS.index(highest) + 1:]]
    ways += [(how, button, {"choices": {name: NOT_SAID}}) for name, how, button in LIMITS if wanted[name] != NOT_SAID]
    ways += [(f"without “{chip.label}”", f"Take off “{chip.label}”", {"take_off": chip.code}) for chip in chips.shown(wanted)
             if chip.code.startswith(("short_stories:", "audiences:"))]
    for how, button, send in ways:
        changed = chips.choose(wanted, send["choices"]) if "choices" in send else chips.without(wanted, send["take_off"])[0]
        if books := len(results(con, search, settings, instead=changed).picks):
            return Looser(books, how, button, send)
    return None


def log_shown(con: sqlite3.Connection, search: int, shown: list[Pick], version: str) -> None:
    """For measuring the picks later. A book counts once in a search, at the place where it was first shown."""
    with con:
        con.executemany("""INSERT INTO event_log (kind, search_id, work_id, position, scoring_version)
                           SELECT 'shown', ?1, ?2, ?3, ?4 WHERE NOT EXISTS
                               (SELECT 1 FROM event_log WHERE kind = 'shown' AND search_id = ?1 AND work_id = ?2)""",
                        [(search, pick.work_id, place, version) for place, pick in enumerate(shown, 1)])


def _momentum(con: sqlite3.Connection, today: date) -> dict[int, float]:
    """For each book of a series, how recently the reader was in it: 1 is now, and it halves every year."""
    latest: dict[int, float] = {}
    readings = history.readings(con)
    books = con.execute("SELECT id, series_id FROM work WHERE series_id IS NOT NULL").fetchall()
    for work, series in books:
        reading = readings.get(work, history.Reading())
        if reading.status == "reading":
            recent = 1.0
        elif reading.last_read:
            recent = 0.5 ** (max(0, (today - history.about(reading.last_read)).days) / 365)
        else:
            continue
        latest[series] = max(recent, latest.get(series, 0.0))
    return {work: latest[series] for work, series in books if series in latest}
