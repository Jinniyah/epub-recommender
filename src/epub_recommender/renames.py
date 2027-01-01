"""Renames library files so their names match what the reader corrected or accepted (CAT-6, ADR-002).

This is the only code that changes anything in the library. It changes the name of a file or an audiobook folder, only after the
reader's OK for that book, and nothing else: no file is overwritten, moved to another folder, deleted or opened.
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple

from . import catalog, copies, corrections, edits, names
from .common.csv_files import write_csv
from .common.filenames import BookName, parse, reading_order, write
from .common.normalize import title_key
from .common.paths import resolve_inside
from .config import Config
from .errors import AppError
from .scanner import EXTENSIONS, VERSION, from_name

FILE = "renamed_files.csv"  # beside the database
COLUMNS = ("old_name", "new_name", "folder", "renamed_at")
LONGEST_NAME = 255
LONGEST_PATH = 259  # Windows Explorer and many other programs can't open a longer one
IN_EFFECT = "r.done AND NOT EXISTS (SELECT 1 FROM renamed_file back WHERE back.undoes_id = r.id AND back.done)"
WHAT = {"ebook": "ebook", "audiobook": "audiobook"}


class File(NamedTuple):
    copy: int
    what: str  # such as "cleaned ebook"
    old: str
    new: str


class Waiting(NamedTuple):
    work: int
    title: str
    files: list[File]


class Done(NamedTuple):
    number: int  # of the change, to undo it
    renamed: list[str]  # what each file is
    skipped: list[tuple[str, str]]  # what it is, and why


# ---- Which names should change

def waiting(con: sqlite3.Connection, work: int | None = None, also_kept: bool = False) -> list[Waiting]:
    """The books with file names that don't match, by title. `also_kept`: also the names that the reader chose to keep."""
    changed = corrections.by_work(con)
    kept = {} if also_kept else dict(con.execute("SELECT copy_id, name FROM kept_name"))
    found: dict[int, Waiting] = {}
    for row in con.execute("""
            SELECT c.*, w.title AS work_title, w.series_number AS work_number, w.series_number_source AS number_source,
                   s.name AS work_series, s.id AS work_series_id
            FROM copy c JOIN work w ON w.id = c.work_id LEFT JOIN series s ON s.id = w.series_id
            WHERE c.path IS NOT NULL AND c.status = 'present' AND (?1 IS NULL OR w.id = ?1)
            ORDER BY w.title COLLATE NOCASE, w.id, c.medium DESC, c.id""", (work,)):
        facts = {field: value for field, value in changed.get(row["work_id"], {}).items()
                 if field in (*corrections.NAMED, *corrections.PLACED)}
        if "number" not in facts and row["number_source"] == "authority":  # looked up, and the reader said yes
            facts["number"] = row["work_number"]
        old = os.path.basename(row["path"])
        if facts and (new := _new_name(con, row, old, facts)) not in (None, old, kept.get(row["id"])):
            found.setdefault(row["work_id"], Waiting(row["work_id"], row["work_title"], [])).files.append(
                File(row["id"], _what(row), old, new))
    return list(found.values())


def _new_name(con: sqlite3.Connection, copy: sqlite3.Row, old: str, facts: Mapping[str, Any]) -> str | None:
    """Only the parts that the reader corrected or accepted change. None if no good name can be made."""
    name, extension = (old, "") if _is_folder(copy) else os.path.splitext(old)
    now = parse(name)
    book = now or BookName(copy["title"], copy["author"], copy["series"], copy["series_number"], copy["series_last_number"])
    if "title" in facts:
        book = replace(book, title=facts["title"])
    if "authors" in facts:
        book = replace(book, author="; ".join(facts["authors"]))
    if "series" in facts:
        book = replace(book, series=facts["series"] or None)
    # A range such as #01-03 stays. So does the number in another series: the corrected one is only right in the series of the book
    same_series = not book.series or "series" in facts or copy["work_series_id"] in names.find_series(con, book.series)
    if "number" in facts and book.last_number is None and same_series:
        book = replace(book, number=facts["number"], series=book.series or copy["work_series"])
    if not book.series:
        book = replace(book, number=None, last_number=None)
    if book == now:
        return old
    if (version := VERSION.search(name)) and not VERSION.search(book.title):  # the next scan only knows the version by this
        book = replace(book, title=f"{book.title} {version[0]}")
    if not book.author:
        return None
    new = reading_order(name) + write(book)
    again = parse(new)  # the next scan must find the same facts in it
    same = (again and title_key(again.title) == title_key(book.title)
            and (again.number, again.last_number) == (book.number, book.last_number))
    return new + extension if same and bool(again.series) == bool(book.series) else None


def _is_folder(copy: sqlite3.Row) -> bool:
    return copy["medium"] == "audiobook" and os.path.splitext(copy["path"])[1].lower() not in EXTENSIONS["audiobook"]


def _what(copy: sqlite3.Row) -> str:
    kind = WHAT[copy["medium"]] + (" folder" if _is_folder(copy) else "")
    return kind if copy["version_kind"] == "original" else f"{copy['version_kind']} {kind}"


def keep(con: sqlite3.Connection, work: int) -> list[int]:
    """The reader wants the old names. Returns the copies, to undo it."""
    files = [file for book in waiting(con, work) for file in book.files]
    with con:
        con.executemany("INSERT INTO kept_name VALUES (?1, ?2) ON CONFLICT DO UPDATE SET name = ?2",
                        [(file.copy, file.new) for file in files])
    return [file.copy for file in files]


def ask_again(con: sqlite3.Connection, copies_: Iterable[int]) -> None:
    with con:
        con.executemany("DELETE FROM kept_name WHERE copy_id = ?", [(copy,) for copy in copies_])


# ---- Renaming

def rename(con: sqlite3.Connection, settings: Config, work: int, new_names: Mapping[str, str], after: int = 0) -> Done:
    """Rename the files of one book. `new_names` has the new name of each copy, exactly as the reader saw them.

    `after` is an earlier try for this book: what that one renamed is undone together with this.
    """
    settle(con, settings)
    files = {str(file.copy): file for book in waiting(con, work, also_kept=True) for file in book.files}
    if not new_names or any(copy not in files or files[copy].new != name for copy, name in new_names.items()):
        raise AppError("The names have changed since this page was opened. Refresh the page and look at them again.")
    if after and _event(con, after)["work_id"] != work:
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    with con:  # before the first file, so what was renamed can be undone also if the app stops halfway
        number = after or con.execute("INSERT INTO event_log (kind, work_id, detail) VALUES ('renamed', ?, '[]')", (work,)).lastrowid
    assert number is not None
    skipped = []
    for copy, name in new_names.items():
        if problem := _rename(con, settings, int(copy), name, event=number):
            skipped.append((files[copy].what, problem))
    with con:
        con.execute("UPDATE event_log SET detail = ? WHERE id = ?", (json.dumps(skipped), number))
    if len(skipped) < len(new_names):
        edits.work_out(con, work)
    return done(con, number)


def done(con: sqlite3.Connection, number: int) -> Done:
    """What an OK renamed, apart from what was undone since, and what it skipped."""
    skipped = json.loads(_event(con, number)["detail"])
    return Done(number, [_what(row) for row in _in_effect(con, number)], [(what, problem) for what, problem in skipped])


def undo(con: sqlite3.Connection, settings: Config, number: int) -> list[str]:
    """Give the files their old names back. Returns what went wrong: a problem for each file that keeps its new name."""
    settle(con, settings)
    rows, problems = _in_effect(con, number), []
    if not rows:
        raise AppError("That was already undone.")
    for row in reversed(rows):
        if row["path"] != row["new_path"]:
            problems.append("it was renamed or moved again since")
        elif problem := _rename(con, settings, row["id"], os.path.basename(row["old_path"]), undoes=row["rename_id"]):
            problems.append(problem)
    if len(problems) < len(rows) and (work := _event(con, number)["work_id"]):
        edits.work_out(con, work)
    return problems


def latest(con: sqlite3.Connection, most: int) -> list[sqlite3.Row]:
    """The last renames that can be undone: the number, the book, and how many files."""
    return con.execute(f"""SELECT e.id, e.work_id AS work, w.title, count(*) AS files
                           FROM renamed_file r JOIN event_log e ON e.id = r.event_id
                           JOIN work w ON w.id = e.work_id WHERE {IN_EFFECT} GROUP BY e.id ORDER BY e.id DESC LIMIT ?""",
                       (most,)).fetchall()


def _event(con: sqlite3.Connection, number: int) -> sqlite3.Row:
    row = con.execute("SELECT work_id, detail FROM event_log WHERE id = ? AND kind = 'renamed'", (number,)).fetchone()
    if row is None:
        raise AppError("There's nothing to undo there.")
    return row


def _in_effect(con: sqlite3.Connection, number: int) -> list[sqlite3.Row]:
    return con.execute(f"SELECT c.*, r.id AS rename_id, r.old_path, r.new_path FROM renamed_file r JOIN copy c ON c.id = r.copy_id"
                       f" WHERE r.event_id = ? AND {IN_EFFECT} ORDER BY r.id", (number,)).fetchall()


def _rename(con: sqlite3.Connection, settings: Config, copy: int, name: str, event: int | None = None, undoes: int | None = None) -> str:
    """Returns why this file was skipped, or nothing if it has its new name."""
    row = con.execute("SELECT * FROM copy WHERE id = ?", (copy,)).fetchone()
    root = Path(settings.library.root)
    if not root.is_dir():
        return f"your book drive isn't connected: the app can't find {root}"
    try:
        old = resolve_inside(root / row["path"], [root / source.path for source in settings.sources])
    except ValueError:
        return "it isn't in one of your library folders"
    if not old.exists():
        return "it isn't in its folder any more"
    if old.name.casefold() != os.path.basename(row["path"]).casefold():  # a link to somewhere else
        return "it is only a link to another file"
    new, path = old.with_name(name), os.path.join(os.path.dirname(row["path"]), name)
    if new.parent != old.parent or len(name) > LONGEST_NAME or _longest(old, new) > max(LONGEST_PATH, _longest(old, old)):
        return "the new name is too long"
    if new.exists() and not new.samefile(old):  # the same file when only capital letters change
        return "there is already something with the new name in that folder"
    if con.execute("SELECT 1 FROM copy WHERE path = ? AND id <> ?", (path, copy)).fetchone():
        return "the app remembers a missing file with the new name"
    with con:
        number = con.execute("INSERT INTO renamed_file (copy_id, old_path, new_path, event_id, undoes_id) VALUES (?, ?, ?, ?, ?)",
                             (copy, row["path"], path, event, undoes)).lastrowid
    assert number is not None
    try:
        os.rename(old, new)  # on Windows this never overwrites
    except OSError as error:
        with con:
            con.execute("DELETE FROM renamed_file WHERE id = ?", (number,))
        if isinstance(error, FileExistsError):
            return "there is already something with the new name in that folder"
        return ("it is open in another program, or Windows doesn't allow a change there" if isinstance(error, PermissionError)
                else "Windows couldn't rename it")
    _renamed(con, number)
    return ""


def _longest(old: Path, new: Path) -> int:
    """The length of the longest path, with everything in the folder, once `old` is called `new`."""
    inside = max((len(str(path)) - len(str(old)) for path in old.rglob("*")), default=0) if old.is_dir() else 0
    return len(str(new)) + inside


def _renamed(con: sqlite3.Connection, number: int) -> None:
    """The file has its new name. Now the app knows it under that name, as after a scan."""
    row = con.execute("SELECT copy_id, new_path FROM renamed_file WHERE id = ?", (number,)).fetchone()
    copy = con.execute("SELECT * FROM copy WHERE id = ?", (row["copy_id"],)).fetchone()
    name = os.path.basename(row["new_path"])
    found = con.execute("SELECT * FROM copy WHERE path = ? AND id <> ?", (row["new_path"], copy["id"])).fetchone()
    folder = _is_folder(copy)
    book = parse(name if folder else os.path.splitext(name)[0])
    with con:
        if found:  # a scan saw the new name before the app knew about it, and took it for a new book
            _same_file(con, found, copy)
        copies.update(con, copy, {"path": row["new_path"], "status": "present"}
                      | (from_name(book, "folder" if folder else "filename") if book else {}))
        con.execute("UPDATE renamed_file SET done = 1 WHERE id = ?", (number,))


def _same_file(con: sqlite3.Connection, found: sqlite3.Row, copy: sqlite3.Row) -> None:
    """`found` is the same file as `copy`, so it goes, and everything known about its book moves."""
    con.execute("UPDATE copy SET derived_from_copy_id = ? WHERE derived_from_copy_id = ? AND id <> ?",
                (copy["id"], found["id"], copy["id"]))
    con.execute("DELETE FROM copy WHERE id = ?", (found["id"],))
    work = found["work_id"]
    if work and copy["work_id"] and work != copy["work_id"] and con.execute(
            "SELECT 1 FROM copy WHERE work_id = ?", (work,)).fetchone() is None:
        catalog.merge_works(con, work, copy["work_id"])


def settle(con: sqlite3.Connection, settings: Config) -> bool:
    """Finish the list after an interruption, such as a power cut: look on the disk whether those files were renamed.

    False if there was nothing to do.
    """
    root = Path(settings.library.root)
    rows = con.execute("SELECT r.*, c.path, c.work_id FROM renamed_file r JOIN copy c ON c.id = r.copy_id WHERE NOT r.done").fetchall()
    if not rows or not root.is_dir():
        return False
    for row in rows:
        old, new = root / row["old_path"], root / row["new_path"]
        renamed = new.exists() and new.resolve().name == new.name and (not old.exists() or old.samefile(new))
        if renamed and row["path"] in (row["old_path"], row["new_path"]):
            _renamed(con, row["id"])
            if row["work_id"]:
                edits.work_out(con, row["work_id"])
        else:
            with con:
                con.execute("DELETE FROM renamed_file WHERE id = ?", (row["id"],))
    return True


def carry_over(con: sqlite3.Connection, restored: sqlite3.Connection) -> int:
    """After an older backup took the place of `con`: tell it about the files renamed since. Returns how many of those it can't know."""
    def key(row: sqlite3.Row) -> tuple[str, str, str]:
        return row["old_path"], row["new_path"], row["renamed_at"]
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'renamed_file'").fetchone():
        return 0  # from before the app could rename files
    known, unknown = {key(row) for row in restored.execute("SELECT * FROM renamed_file")}, 0
    for row in con.execute("SELECT * FROM renamed_file ORDER BY id").fetchall():
        if key(row) in known:
            continue
        # Not known there: a file that was added or moved since. The next scan finds the moved ones
        copy = restored.execute("SELECT id FROM copy WHERE path = ? AND id = ?", (row["old_path"], row["copy_id"])).fetchone()
        # In the backup, another book can still have the new name
        if copy is None or restored.execute("SELECT 1 FROM copy WHERE path = ? AND id <> ?", (row["new_path"], copy["id"])).fetchone():
            unknown += row["done"]
            continue
        with restored:
            number = restored.execute("INSERT INTO renamed_file (copy_id, old_path, new_path, renamed_at) VALUES (?, ?, ?, ?)",
                                      (copy["id"], *key(row))).lastrowid
        assert number is not None
        if row["done"]:  # otherwise `settle` looks on the disk, as after any other interruption
            _renamed(restored, number)
    return unknown


# ---- The list for clearing old names from another copy of the library

def save_list(con: sqlite3.Connection, path: Path) -> bool:
    """Every old name that no file has any more, with the name it has now. False if the list is open in another program."""
    rows = con.execute("""SELECT r.old_path, c.path, r.renamed_at FROM renamed_file r JOIN copy c ON c.id = r.copy_id
                          WHERE r.done ORDER BY r.id""").fetchall()
    # Windows sees no difference between capital and small letters, so a name that only differs in those is still in use
    used = {path.casefold() for (path,) in con.execute("SELECT path FROM copy WHERE path IS NOT NULL AND status = 'present'")}
    newest = {row["old_path"]: row for row in rows if row["old_path"].casefold() not in used}
    try:
        write_csv(path, COLUMNS, [{"old_name": os.path.basename(row["old_path"]), "new_name": os.path.basename(row["path"]),
                                   "folder": os.path.dirname(row["old_path"]), "renamed_at": row["renamed_at"]} for row in newest.values()])
    except PermissionError:
        return False  # nothing is lost: the next rename writes the whole list again
    return True


def in_words(files: Sequence[str]) -> str:
    """Such as "the ebook, the cleaned ebook and 2 audiobook folders"."""
    count: dict[str, int] = defaultdict(int)
    for what in files:
        count[what] += 1
    words = [f"the {what}" if number == 1 else f"{number} {what}s" for what, number in count.items()]
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else "nothing"
