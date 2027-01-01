"""The "Series" page: every series on one page, with the next book of each (SER-1)."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Collection, Sequence

from flask import Blueprint, render_template, request

from . import finding, history, missing, picks, tastes
from .common.normalize import title_key
from .lookup import Facts
from .names import natural
from .page_tools import library, tools

pages = Blueprint("all_series", __name__)
ROWS = 30  # for each "Show more"
TABS = {"ready": "Next book ready", "missing": "Next book missing", "done": "Nothing left to read", "new": "Not started"}


@pages.get("/series")
def all_series():
    con, sought = library(), request.args.get("q", "").strip()[:200]
    wanted = title_key(sought).split()
    tabs: dict[str, list[Facts]] = {tab: [] for tab in TABS}
    for item in every(con, tastes.loved_works(con, tools().settings.preferences)):
        if all(word in item["known"] for word in wanted):
            tabs[item["tab"]].append(item)
    tab = request.args.get("tab", "")
    if tab not in TABS:
        tab = next((name for name, items in tabs.items() if items), "ready")
    found = sorted(tabs[tab], key=(lambda item: title_key(item["name"])) if tab == "new" else _newest)
    page = finding.page_number()
    shown, rest = found[:ROWS * page], found[ROWS * page:]
    gaps = {series.id: series.gaps for series in missing.find(con)} if tab == "missing" else {}
    lines = [item | finding.next_step(item["books"], item["next"], item["start"], item["any_order"])
             | {"progress": finding.progress(item["books"]), "last_read": finding.last_read(item["books"]),
                "gap": _first_gap(item["books"], gaps.get(item["id"], []))} for item in shown]
    return render_template("all_series.html", tab=tab, tabs=TABS, counts={name: len(items) for name, items in tabs.items()},
                           sought=sought, series=lines, total=len(found), more=rest[0]["id"] if rest else None, page=page)


def every(con: sqlite3.Connection, loved: Collection[int] = ()) -> list[Facts]:
    """Each series with a book that is owned or was read, with what its line needs. Everything is asked once, not once a series.

    `loved` is as in `picks.next_in_series`.
    """
    readings, following, unread = history.readings(con), picks.next_in_series(con, loved), history.Reading()
    books, people, others = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in con.execute("""SELECT work.id, title, series_id, series.name AS series, series_number,
                                     EXISTS (SELECT 1 FROM copy WHERE work_id = work.id AND status = 'present') AS owned
                              FROM work JOIN series ON series.id = series_id ORDER BY series_number IS NULL, series_number, work.id"""):
        reading = readings.get(row["id"], unread)
        place = f"{row['series_number']:g}" if row["series_number"] is not None else ""
        books[row["series_id"]].append(dict(row) | {"place": place, "now": history.choice_of(reading), "begun": reading.begun,
                                                    "last_read": reading.last_read})
    for series, name in con.execute("SELECT series_id, name FROM series_person JOIN person ON person.id = person_id ORDER BY name"):
        people[series].append(natural(name))
    for series, name in con.execute("SELECT series_id, name FROM series_alias"):
        others[series].append(name)
    found, by_id = [], {book["id"]: book for mine in books.values() for book in mine}
    for row in con.execute("SELECT s.id, s.name, s.any_order, p.id AS above_id, p.name AS above FROM series s"
                           " LEFT JOIN series p ON p.id = s.parent_id"):
        mine = books[row["id"]]
        if any(book["owned"] or book["now"] != "unread" for book in mine):
            # The start of a universe can be a book of another series in it
            start = [by_id[following[row["id"]][0]]] if row["id"] in following else []
            names = [row["name"], row["above"] or "", *people[row["id"]], *others[row["id"]]]
            found.append(dict(row) | {"books": mine, "authors": " and ".join(people[row["id"]]), "next": following.get(row["id"]),
                                      "start": start,
                                      "known": " ".join(map(title_key, names)), "tab": _tab(mine, following.get(row["id"]))})
    return found


def _tab(books: Sequence[Facts], following: tuple[int, str] | None) -> str:
    if any(book["now"] == "reading" for book in books):
        return "ready"
    if not any(book["owned"] and book["now"] == "unread" for book in books):
        return "done"
    if not any(book["begun"] for book in books):
        return "new"
    return "ready" if following and not following[1] else "missing"


def _newest(item: Facts) -> tuple[bool, int, str]:
    """The books being read come first. A series without a date comes last."""
    days = [history.about(book["last_read"]).toordinal() for book in item["books"] if book["last_read"]]
    return all(book["now"] != "reading" for book in item["books"]), -max(days, default=0), title_key(item["name"])


def _first_gap(books: Sequence[Facts], gaps: Sequence[missing.Gap]) -> int | None:
    """The first missing book after the last one that was read."""
    done = max((book["series_number"] for book in books if book["now"] != "unread" and book["series_number"] is not None), default=0)
    return next((gap.number for gap in gaps if gap.number > done), None)
