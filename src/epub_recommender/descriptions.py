"""Descriptions for the books that have none in their files or in Libib (ADR-011)."""
from __future__ import annotations

import random
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .common import open_library
from .common.authorities import Web
from .common.open_library import Record
from .common.sanitize import plain_text
from .outside import Progress, ask_each

Ask = Callable[[str, str], list[Record]]


@dataclass(frozen=True)
class Question:
    """A title and a last name are sent. The author keys are only for checking the answer."""
    work_id: int
    title: str
    last_name: str
    author_keys: frozenset[str]


def pending(con: sqlite3.Connection) -> list[Question]:
    """Owned books without any description that weren't looked up yet. Mixed, so the first few are a fair sample."""
    keys: dict[int, set[str]] = {}
    for work, key in con.execute("SELECT a.work_id, n.key FROM work_author a JOIN person_alias n ON n.person_id = a.person_id"):
        keys.setdefault(work, set()).add(key)
    rows = con.execute("""
        SELECT w.id, w.title, p.name FROM work w
        JOIN work_author a ON a.work_id = w.id AND a.position = 1 JOIN person p ON p.id = a.person_id
        WHERE EXISTS (SELECT 1 FROM copy WHERE work_id = w.id AND status = 'present')
          AND NOT EXISTS (SELECT 1 FROM copy WHERE work_id = w.id AND blurb <> '')
          AND NOT EXISTS (SELECT 1 FROM libib_row WHERE work_id = w.id AND data->>'description' <> '')
          AND NOT EXISTS (SELECT 1 FROM work_description WHERE work_id = w.id)
          AND NOT EXISTS (SELECT 1 FROM correction WHERE work_id = w.id AND field = 'description')
        ORDER BY w.id""").fetchall()
    random.Random(0).shuffle(rows)
    return [Question(work, title, author.split(",")[0].strip(), frozenset(keys.get(work, ()))) for work, title, author in rows]


def default(con: sqlite3.Connection, work: int) -> tuple[str, str | None]:
    """The description of a book and where it comes from: its files, else Libib, else Open Library."""
    row = con.execute("""
        SELECT blurb, blurb_source, 1 AS rank, id FROM copy WHERE work_id = ?1 AND blurb <> ''
        UNION ALL SELECT data->>'description', 'libib', 2, libib_id FROM libib_row WHERE work_id = ?1 AND data->>'description' <> ''
        UNION ALL SELECT text, source, 3, 0 FROM work_description WHERE work_id = ?1 AND text IS NOT NULL ORDER BY rank, id""",
                      (work,)).fetchone()
    return (plain_text(row[0]), row[1]) if row else ("", None)


def service() -> Ask:
    web = Web()
    return lambda title, last_name: open_library.search(title, last_name, web.get)


def look_up(con: sqlite3.Connection, questions: Sequence[Question], ask: Ask, progress: Progress) -> int:
    """Returns how many were found."""
    found = 0

    def save(question: Question, records: list[Record]) -> None:
        nonlocal found
        record = open_library.best(records, question.title, question.author_keys)
        found += record is not None
        with con:
            con.execute("INSERT INTO work_description (work_id, source, source_key, text) VALUES (?, ?, ?, ?)",
                        (question.work_id, open_library.NAME, *((record.key, record.text) if record else (None, None))))
    ask_each(open_library.NAME, questions, lambda question: ask(question.title, question.last_name), save, progress)
    return found
