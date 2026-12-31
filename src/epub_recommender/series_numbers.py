"""Unknown series numbers: suggestions from outside sources and from copies that disagree, for a person to accept (ADR-011)."""
from __future__ import annotations

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import reports
from .common.authorities import SERVICES, Place, Web
from .errors import AppError

log = logging.getLogger(__name__)

FILE = "numbers.csv"
BOOK, TITLE, AUTHOR, SERIES, NUMBER, SAID_BY, ANSWER = COLUMNS = (
    "Book ID", "Title", "Author", "Series", "Suggested number", "Said by", "Right? (yes or no)")
FAILURES_IN_A_ROW = 3
COPIES = "Your copies"  # listed like a service, when the copies of one book have different numbers

Ask = Callable[[str, str], Place]


@dataclass(frozen=True)
class Question:
    """What would be sent: a title and a last name."""
    work_id: int
    title: str
    last_name: str


def pending(con: sqlite3.Connection, service: str) -> list[Question]:
    """Owned books in a series at an unknown number, that this service hasn't been asked about. No omnibuses."""
    rows = con.execute("""
        SELECT w.id, w.title, p.name FROM work w
        JOIN work_author a ON a.work_id = w.id AND a.position = 1 JOIN person p ON p.id = a.person_id
        WHERE w.series_id IS NOT NULL AND w.series_number IS NULL
          AND EXISTS (SELECT 1 FROM copy WHERE work_id = w.id AND status = 'present')
          AND NOT EXISTS (SELECT 1 FROM copy WHERE work_id = w.id AND series_last_number IS NOT NULL)
          AND NOT EXISTS (SELECT 1 FROM number_suggestion WHERE work_id = w.id AND service = ?)
        ORDER BY w.id""", (service,))
    return [Question(work, title, author.split(",")[0].strip()) for work, title, author in rows]


def ask_services() -> dict[str, Ask]:
    """The real services, each at its own pace."""
    def ask(service: str) -> Ask:
        web = Web()
        return lambda title, last_name: SERVICES[service](title, last_name, web.get)
    return {service: ask(service) for service in SERVICES}


def run(con: sqlite3.Connection, services: Mapping[str, Ask], progress: Callable[[str, int, int], None]) -> None:
    """Ask every service about its pending books. Each answer is saved at once, so stopping loses nothing."""
    for service, ask in services.items():
        questions, failures = pending(con, service), 0
        for done, question in enumerate(questions, start=1):
            try:
                place = ask(question.title, question.last_name)
            except (OSError, ValueError, LookupError, TypeError) as error:  # no connection, or not the expected answer
                log.warning("%s gave no usable answer: %s", service, type(error).__name__)
                failures += 1
                if failures == FAILURES_IN_A_ROW:
                    raise AppError(f"{service} isn't answering. Everything found so far is saved: try again later.") from None
                continue
            failures = 0
            with con:
                con.execute("INSERT INTO number_suggestion (work_id, service, series_name, number) VALUES (?, ?, ?, ?)",
                            (question.work_id, service, place.series, place.number))
            progress(service, done, len(questions))


def ask_which(con: sqlite3.Connection, disputes: Mapping[int, Collection[float]]) -> None:
    """Put the numbers that the copies of a work disagree about in the list. A yes is kept, even if they agree later."""
    said = {(work, number) for work, numbers in disputes.items() for number in numbers}
    for work, number in con.execute("SELECT work_id, number FROM number_suggestion WHERE service = ?"
                                    " AND accepted IS NOT 1", (COPIES,)).fetchall():
        if (work, number) not in said:
            con.execute("DELETE FROM number_suggestion WHERE (work_id, service, number) = (?, ?, ?)", (work, COPIES, number))
    con.executemany("INSERT OR IGNORE INTO number_suggestion (work_id, service, number) VALUES (?, ?, ?)",
                    [(work, COPIES, number) for work, number in sorted(said)])


def apply_edits(con: sqlite3.Connection, path: Path) -> None:
    """Save the answers. A cleared one is forgotten. With an unclear one, nothing is saved."""
    if not path.exists():
        return
    rows = [(row, reports.yes_or_no(row[ANSWER], f"\"{row[TITLE]}\" in the number list"))
            for row in reports.read_edited(path, COLUMNS)]
    accepted = defaultdict(set)
    for row, right in rows:
        if right:
            accepted[row[BOOK]].add(row[NUMBER])
            if len(accepted[row[BOOK]]) > 1:
                raise AppError(f"In the number list, \"{row[TITLE]}\" has a yes for two numbers.")
    with con:
        for row, right in rows:
            try:
                con.execute("UPDATE number_suggestion SET accepted = ? WHERE work_id = ? AND number = ?",
                            (right, int(row[BOOK]), float(row[NUMBER])))
            except ValueError:
                raise AppError(f"In the number list, the book ID or number of \"{row[TITLE]}\" was changed. "
                               "Undo that, or delete the file and scan to get a new one.") from None


def update_list(con: sqlite3.Connection, path: Path) -> int:
    """Write the suggestions, open ones first. Returns how many books are waiting for an answer.

    A book whose number is clear from its files or Libib isn't listed.
    """
    suggestions: dict[tuple[int, float], list[sqlite3.Row]] = defaultdict(list)
    for row in con.execute("""
            SELECT n.*, w.title, s.name AS series, (SELECT p.name FROM work_author a JOIN person p ON p.id = a.person_id
                                                    WHERE a.work_id = w.id ORDER BY a.position) AS author
            FROM number_suggestion n JOIN work w ON w.id = n.work_id JOIN series s ON s.id = w.series_id
            WHERE n.number IS NOT NULL AND (w.series_number IS NULL OR w.series_number_source = 'authority')
            ORDER BY n.service"""):
        suggestions[row["work_id"], row["number"]].append(row)
    answered = {work for (work, _number), rows in suggestions.items() if rows[0]["accepted"]}
    rows = [{BOOK: work, TITLE: said[0]["title"], AUTHOR: said[0]["author"], SERIES: said[0]["series"], NUMBER: f"{number:g}",
             SAID_BY: "; ".join(f"{row['service']}: {row['series_name'] or row['series']} #{number:g}" for row in said),
             ANSWER: {None: "", 0: "no", 1: "yes"}[said[0]["accepted"]]}
            for (work, number), said in suggestions.items()]
    waiting = {row[BOOK] for row in rows if not row[ANSWER]} - answered
    rows.sort(key=lambda row: (row[BOOK] not in waiting, row[AUTHOR].lower(), row[SERIES].lower(), row[TITLE].lower(),
                               float(row[NUMBER])))
    reports.write(path, COLUMNS, rows)
    return len(waiting)


def accepted_numbers(con: sqlite3.Connection) -> dict[int, float]:
    return dict(con.execute("SELECT work_id, number FROM number_suggestion WHERE accepted = 1").fetchall())
