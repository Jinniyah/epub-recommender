"""Decides which books a search may show at all (ADR-007). How well they fit is for the scoring.

Only what would make a pick wrong is a filter. Genres, tones, content to avoid and the like only move a book up or down,
and the romance pairing does neither.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from typing import NamedTuple

from . import history, profiles, tastes
from .config import Preferences
from .lookup import current_profiles
from .profiles import Profile
from .wishes import NOT_SAID, Wishes

MEDIUM = {"digital": "ebook", "audio": "audiobook", "paper": "physical"}
SHORT_STORIES = ("collection", "anthology")


class Choice(NamedTuple):
    profiles: dict[int, Profile]  # of the books that may be shown, by work ID
    left_out: Counter[str]  # owned books that may not, counted by the first reason found


def choose(con: sqlite3.Connection, wishes: Wishes, preferences: Preferences) -> Choice:
    copies = defaultdict(list)
    for copy in con.execute("SELECT work_id, medium, version_kind FROM copy WHERE status = 'present' AND work_id IS NOT NULL"):
        copies[copy["work_id"]].append(copy)
    works = {row["id"]: row for row in con.execute("SELECT id, series_id, work_type FROM work")}
    readings = history.readings(con)
    loved = {work for works in tastes.find_loved(con, preferences).values() for work in works}  # so they were read
    started = {works[work]["series_id"] for work in loved}
    started |= {works[work]["series_id"] for work, reading in readings.items() if reading.status != "unread" and not reading.unwanted}
    never = {work for (work,) in con.execute("SELECT work_id FROM feedback WHERE outcome = 'never' AND undone_at IS NULL")}
    known = current_profiles(con)

    def reason_against(work: int) -> str | None:
        series = works[work]["series_id"]
        in_started_series = series is not None and series in started
        right = [copy for copy in copies[work] if wishes["format"] == NOT_SAID or copy["medium"] == MEDIUM[wishes["format"]]]
        if not right:
            return "another format"
        if wishes["version"] != NOT_SAID and all(copy["version_kind"] != wishes["version"] for copy in right):
            return f"no {wishes['version']} copy"
        status = readings.get(work, history.Reading()).status
        if work in never or status == "didnt_finish":
            return "life is too short"
        if work in loved or status != "unread":
            return "already read or started"
        if wishes["mode"] == "continue" and not in_started_series:
            return "not in a series you started"
        if wishes["mode"] == "new" and in_started_series:
            return "in a series you started"
        if work not in known:
            return "no profile yet"
        return _profile_reason(known[work], works[work]["work_type"], wishes, preferences)

    allowed, left_out = {}, Counter()
    for work in sorted(copies):
        if reason := reason_against(work):
            left_out[reason] += 1
        else:
            allowed[work] = known[work]
    return Choice(allowed, left_out)


def _wants_nonfiction(wishes: Wishes) -> bool:
    return "nonfiction" not in wishes["not_genres"] and ("nonfiction" in wishes["genres"] or bool(wishes["subjects"]))


def _is_nonfiction(profile: Profile) -> bool:
    """Essays are a collection or an anthology, so their subject tells."""
    return ("nonfiction" in (profile["work_type"], profile["genre_primary"])
            or (profile["work_type"] in SHORT_STORIES and profile["nonfiction"]["subject"] != "not nonfiction"))


def _profile_reason(profile: Profile, work_type: str | None, wishes: Wishes, preferences: Preferences) -> str | None:
    """`work_type` is what the catalog knows. It goes before the AI's answer."""
    if profile["dont_recommend"]:
        return "never recommend"
    if _is_nonfiction(profile) and not _wants_nonfiction(wishes):
        return "nonfiction"
    if ((work_type or profile["work_type"]) in SHORT_STORIES) != wishes["short_stories"]:
        return "not short stories" if wishes["short_stories"] else "short stories"
    if profile["audience"] not in (wishes["audiences"] or preferences.audiences):
        return "another audience"
    highest = preferences.highest_rating if wishes["highest_rating"] == NOT_SAID else wishes["highest_rating"]
    if highest != profiles.RATINGS[-1]:
        if profile["confidence"] < profiles.UNSURE:  # a limit is a promise, and this rating is a guess
            return "rating not sure"
        if profiles.RATINGS.index(profiles.content_rating(profile).label) > profiles.RATINGS.index(highest):
            return "rated too high"
    return None
