"""The "My reading" page: every book that was read or given up on, and correcting when and how it was (TRK-4, TRK-6)."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, render_template, request

from . import elsewhere, finding, history, lookup
from .book_pages import OPINIONS
from .common.normalize import title_key
from .lookup import Facts
from .page_tools import library, tools

pages = Blueprint("reading", __name__)
ROWS = 20  # for each "Show more"
TABS = {"read": "Read", "didnt_finish": history.CHOICES["didnt_finish"]}
SORTS = {"newest": "Newest first", "title": "Title", "author": "Author", "rating": "Rating"}
NO_DATE = "none"


@pages.get("/my-reading")
def my_reading():
    con, today, now = library(), date.today().isoformat(), history.readings(library())
    times = {"read": history.ended(con, "finished"),
             "didnt_finish": {work: rows for work, rows in history.ended(con, "didnt_finish").items()
                              if now[work].status == "didnt_finish"}}
    tab = _choice("tab", TABS)
    books = [book | _when(times[tab][book["id"]]) | {"stars": now[book["id"]].rating} for book in lookup.books(con, list(times[tab]))]
    years = sorted({year for book in books for year in book["years"]}, reverse=True)
    sort, when = _choice("sort", SORTS), _choice("when", ("", *years, NO_DATE))
    sought, unrated = request.args.get("q", "").strip()[:200], tab == "read" and "unrated" in request.args
    found = sorted((book for book in books if _fits(book, when, sought, unrated)), key=ORDER[sort])
    page = finding.page_number()
    shown, rest = found[:ROWS * page], found[ROWS * page:]
    finishes = [row["date"] for rows in times["read"].values() for row in rows]
    return render_template(
        "my_reading.html", tab=tab, tabs=TABS, counts={name: len(rows) for name, rows in times.items()}, sort=sort, sorts=SORTS,
        when=when, years=years, none=NO_DATE, sought=sought, unrated=unrated, books=finding.rows(con, shown, tools().covers),
        total=len(found), more=rest[0]["id"] if rest else None, page=page, today=today, opinions=OPINIONS,
        american=history.american_day(date.today()), sources=elsewhere.sources(con),
        this_year=sum((day or "")[:4] == today[:4] for day in finishes),
        undated=sum(not any(row["date"] for row in rows) for rows in times["read"].values()))


def _choice(name: str, known) -> str:
    """What the address says, or else the first one."""
    sent = request.args.get(name, "")
    return sent if sent in known else next(iter(known))


def _when(times) -> Facts:
    """`event` is the last time, as on the book's own page. `also` are the other days it was read that are known."""
    days = [row["date"] for row in times if row["date"]]
    return {"event": times[-1], "last": max(days, default=""), "years": {day[:4] for day in days}, "times": len(times),
            "also": sorted(row["date"] for row in times[:-1] if row["date"])}


def _fits(book: Facts, when: str, sought: str, unrated: bool) -> bool:
    known = f"{title_key(book['title'])} {title_key(book['authors'] or '')}"
    return ((not when or when in book["years"] or when == NO_DATE and not book["last"])
            and (not sought or all(word in known for word in title_key(sought).split())) and (not unrated or book["stars"] is None))


def _newest(book: Facts) -> tuple[int, int]:
    return -history.about(book["last"]).toordinal() if book["last"] else 0, -book["event"]["id"]


def _title(book: Facts) -> tuple[str, int]:
    return title_key(book["title"]), book["id"]


ORDER = {"newest": _newest, "title": _title, "author": lambda book: (not book["authors"], (book["authors"] or "").casefold(), _title(book)),
         "rating": lambda book: (-(book["stars"] or 0), _newest(book))}
