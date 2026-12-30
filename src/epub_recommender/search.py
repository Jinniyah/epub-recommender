"""Runs a whole search: filters, scoring, the optional AI order, and the right book of each series (ADR-007)."""
from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterable
from datetime import date
from typing import NamedTuple

from . import filters, history, picks, ranking, rerank, tastes, wishes
from .config import Config
from .errors import AppError
from .ranking import Pick
from .spending import Ask
from .tastes import Adjustment


class Results(NamedTuple):
    picks: list[Pick]  # every book that may be shown, best first. `picks.fill` takes the ones to show
    left_out: Counter[str]  # owned books that may not, counted by reason
    problems: list[str]  # for the reader
    version: str  # of the scoring, to log with every pick that is shown


def results(con: sqlite3.Connection, search: int, settings: Config, ask: Ask | None = None,
            reasons: Iterable[Adjustment] = (), today: date | None = None) -> Results:
    """The results of a saved search. `ask` is for the AI order, and only used if the reader turned that on.

    `reasons` are the reader's answers to earlier picks.
    """
    request, wanted = wishes.load(con, search)
    standing = tastes.read(con, settings.preferences)
    adjustments = [*standing.adjustments, *reasons]
    choice = filters.choose(con, wanted, settings.preferences)
    recent = _momentum(con, today or date.today()) if wanted["mode"] == "continue" else {}
    ranked = ranking.rank(choice.profiles, wanted, adjustments, standing.loved, recent)
    loved = {work for works in tastes.find_loved(con, settings.preferences).values() for work in works}
    found = picks.in_reading_order(con, ranked, wanted, loved)
    problems, version = list(standing.problems), ranking.VERSION
    if settings.llm.rerank and ask and len(found) > 1:
        try:
            order = rerank.best_first(con, search, request, found, choice.profiles, ask, settings.llm)
        except AppError as error:
            problems.append(str(error))  # the scored order is good enough to go on with
        else:
            found = rerank.reorder(found, order, ranking.disliked(choice.profiles, wanted, adjustments))
            version += f"+ai{rerank.VERSION}"
    return Results(found, choice.left_out, problems, version)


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
            day = date.fromisoformat(reading.last_read + {4: "-07-01", 7: "-15"}.get(len(reading.last_read), ""))
            recent = 0.5 ** (max(0, (today - day).days) / 365)
        else:
            continue
        latest[series] = max(recent, latest.get(series, 0.0))
    return {work: latest[series] for work, series in books if series in latest}
