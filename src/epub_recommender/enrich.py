"""Has the AI describe every owned book once (ADR-006). Each profile is saved with its cost as soon as it arrives."""
from __future__ import annotations

import json
import logging
import random
import re
import sqlite3
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from . import profiles, spending
from .common.llm import Answer, LLMError, Usage
from .common.normalize import title_key
from .common.sanitize import plain_text
from .config import Llm
from .errors import AppError
from .names import AUTHORS
from .spending import Ask

log = logging.getLogger(__name__)

AT_ONCE = 8
LONGEST_DESCRIPTION = 1200
USUAL_ANSWER = 500  # tokens; for the estimate only
SECONDS = 0.55  # for each book, measured on a full run
SAVED = "Everything finished so far is saved. Run it again to carry on."


@dataclass(frozen=True)
class Book:
    work_id: int
    details: str  # all that is sent about it


def pending(con: sqlite3.Connection, work: int | None = None) -> list[Book]:
    """Owned books without a profile from the current question and with the description found or typed since.

    With `work` only that one, and it doesn't have to be owned: a book read elsewhere is described one at a time, when asked.

    Mixed, so the first few are a fair sample.
    """
    rows = con.execute(f"""
        SELECT w.id, w.title, w.series_number, s.name AS series,
               {AUTHORS} AS author,
               coalesce(c.value ->> '$', (SELECT blurb FROM copy WHERE work_id = w.id AND blurb <> '' ORDER BY id LIMIT 1),
                        (SELECT data->>'description' FROM libib_row WHERE work_id = w.id
                         AND data->>'description' <> '' ORDER BY libib_id LIMIT 1), d.text) AS description,
               (SELECT data->>'length' FROM libib_row WHERE work_id = w.id
                AND data->>'length' <> '' ORDER BY libib_id LIMIT 1) AS pages
        FROM work w LEFT JOIN series s ON s.id = w.series_id LEFT JOIN work_description d ON d.work_id = w.id
            LEFT JOIN correction c ON c.work_id = w.id AND c.field = 'description'
        WHERE CASE WHEN ?2 IS NULL THEN EXISTS (SELECT 1 FROM copy WHERE work_id = w.id AND status = 'present') ELSE w.id = ?2 END
          AND NOT EXISTS (SELECT 1 FROM profile WHERE work_id = w.id AND prompt_version = ?1
                          AND (d.text IS NULL OR created_at >= d.looked_up_at) AND (c.value IS NULL OR created_at >= c.changed_at))
        ORDER BY w.id""", (profiles.VERSION, work)).fetchall()
    random.Random(0).shuffle(rows)
    return [Book(row["id"], _details(row)) for row in rows]


def named(con: sqlite3.Connection, books: Sequence[Book], titles: Sequence[str]) -> list[Book]:
    """The books with these titles. A title that isn't there, or that several books have, is a mistake to report."""
    keys = dict(con.execute("SELECT id, title_key FROM work").fetchall())
    found = {}
    for title in titles:
        same = [book for book in books if keys[book.work_id] == title_key(title)]
        if len(same) != 1:
            raise AppError(f"{len(same) or 'No'} books without a profile are called \"{title}\". Nothing was sent.")
        found[same[0].work_id] = same[0]
    return list(found.values())


def _details(row: sqlite3.Row) -> str:
    """Only facts about the book. Nothing about the reader, such as tags, notes, ratings or dates."""
    details = {"title": row["title"], "author": row["author"], "series": row["series"]}
    if row["series_number"] is not None:
        details["number in series"] = f"{row['series_number']:g}"
    if row["pages"] and re.fullmatch(r"[1-9]\d{0,4}", row["pages"]):
        details["pages"] = row["pages"]
    details["description"] = plain_text(row["description"] or "")[:LONGEST_DESCRIPTION]
    return "Book details:\n" + json.dumps({name: value for name, value in details.items() if value}, ensure_ascii=False)


def _sent(book: Book) -> tuple[str, str, str]:
    return profiles.PROMPT, json.dumps(profiles.SCHEMA), book.details


def estimate(books: Sequence[Book], settings: Llm) -> float:
    """Dollars it will probably cost: a token is about four letters."""
    letters = sum(len(text) for book in books for text in _sent(book))
    return spending.model_for(settings).cost(Usage(letters // 4, USUAL_ANSWER * len(books)))


def first_steps(con: sqlite3.Connection, settings: Llm) -> dict[str, float | None] | None:
    """What has to happen before the app can suggest anything: a scan, or a first run of the AI. None once that's done."""
    if con.execute("SELECT 1 FROM profile JOIN copy USING (work_id) WHERE prompt_version = ? AND status = 'present' LIMIT 1",
                   (profiles.VERSION,)).fetchone():
        return None
    books = pending(con)
    try:
        cost = estimate(books, settings)
    except AppError:  # another model, and nobody knows what it costs
        cost = None
    return {"books": len(books), "cost": cost, "minutes": max(1, round(len(books) * SECONDS / 60))}


def run(con: sqlite3.Connection, books: Sequence[Book], ask: Ask, settings: Llm,
        progress: Callable[[int, int], None], after: str = f" {SAVED}") -> int:
    """Make the profiles, a few at a time. Returns how many books got no usable answer.

    `after` is what an error message ends with. A question is only asked if the most it could
    cost fits in what is left of the monthly limit.
    """
    model, failed, done = spending.model_for(settings), 0, 0
    with ThreadPoolExecutor(AT_ONCE) as pool:
        while done < len(books):
            left, most = spending.left(con, settings), 0.0
            batch = []
            for book in books[done:done + AT_ONCE]:
                cost = model.cost(model.most(*_sent(book)))
                if most + cost > left:
                    break
                most += cost
                batch.append(book)
            if not batch:
                raise AppError(f"{spending.limit_reached(settings)}{after}")
            with spending.set_aside(con, settings, most, after):
                errors = _ask_all(con, pool, batch, ask, settings)
            if len(errors) == len(batch):
                raise AppError(f"{errors[0]}{after}")
            failed += len(errors)
            done += len(batch)
            progress(done, len(books))
    return failed


def _ask_all(con: sqlite3.Connection, pool: ThreadPoolExecutor, batch: Sequence[Book], ask: Ask,
             settings: Llm) -> list[LLMError]:
    """Ctrl+C waits for the answers already on their way: they are paid for, so they are saved too."""
    waiting = {pool.submit(ask, book.details): book for book in batch}
    errors: list[LLMError] = []
    stopped = False
    while waiting:
        try:
            for answer in as_completed(list(waiting)):
                if error := _save(con, waiting[answer], answer, settings):
                    errors.append(error)
                del waiting[answer]
        except KeyboardInterrupt:
            stopped = True
    if stopped:
        raise AppError(f"Stopped. {SAVED}")
    return errors


def _save(con: sqlite3.Connection, book: Book, answer: Future[Answer], settings: Llm) -> LLMError | None:
    try:
        found = answer.result()
    except LLMError as error:
        log.warning("No profile for work %d: %s", book.work_id, error)
        with con:
            spending.record(con, "profile", settings, spending.owed(settings, error, *_sent(book)))
        return error
    profile = profiles.tidy(found.data)
    with con:  # together, so a profile is never saved without its cost
        spending.record(con, "profile", settings, found.usage)
        # Nothing, if the reader removed the book while the question was on its way
        con.execute("INSERT INTO profile (work_id, data, model, prompt_version, confidence)"
                    " SELECT id, ?2, ?3, ?4, ?5 FROM work WHERE id = ?1",
                    (book.work_id, json.dumps(profile, ensure_ascii=False), settings.model, profiles.VERSION,
                     profile["confidence"]))
    return None
