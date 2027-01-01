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

from . import copies, corrections, edits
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
            SELECT c.*, w.title AS work_title, w.series_number AS work_number, w.series_number_source AS number_source, s.name AS work_series
            FROM copy c JOIN work w ON w.id = c.work_id LEFT JOIN series s ON s.id = w.series_id
            WHERE c.path IS NOT NULL AND c.status = 'present' AND (?1 IS NULL OR w.id = ?1)
            ORDER BY w.title COLLATE NOCASE, w.id, c.medium DESC, c.id""", (work,)):
        facts = {field: value for field, value in changed.get(row["work_id"], {}).items() if field in (*corrections.NAMED, *corrections.PLACED)}
        if "number" not in facts and row["number_source"] == "authority":  # looked up, and the reader said yes
            facts["number"] = row["work_number"]
        old = os.path.basename(row["path"])
        if facts and (new := _new_name(row, old, facts)) not in (None, old, kept.get(row["id"])):
            found.setdefault(row["work_id"], Waiting(row["work_id"], row["work_title"], [])).files.append(File(row["id"], _what(row), old, new))
    return list(found.values())


def _new_name(copy: sqlite3.Row, old: str, facts: Mapping[str, Any]) -> str | None:
    """Only the parts that the reader corrected or accepted change. None if no good name can be made."""
    name, extension = (old, "") if _is_folder(copy) else os.path.splitext(old)
    now = parse(name)
    book = now or BookName(copy["title"], copy["author"], copy["series"], copy["series_number"], copy["series_last_number"])
    if "title" in facts:
        version = VERSION.search(book.title)
        book = replace(book, title=facts["title"] + (f" {version[0]}" if version and not VERSION.search(facts["title"]) else ""))
    if "authors" in facts:
        book = replace(book, author="; ".join(facts["authors"]))
    if "series" in facts:
        book = replace(book, series=facts["series"] or None)
    if "number" in facts and book.last_number is None:  # a range such as #01-03 stays
        book = replace(book, number=facts["number"], series=book.series or copy["work_series"])
    if not book.series:
        book = replace(book, number=None, last_number=None)
    if book == now:
        return old
    if not book.author:
        return None
    new = reading_order(name) + write(book)
    again = parse(new)  # the next scan must find the same facts in it
    same = again and title_key(again.title) == title_key(book.title) and (again.number, again.last_number) == (book.number, book.last_number)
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
        con.executemany("INSERT INTO kept_name VALUES (?1, ?2) ON CONFLICT DO UPDATE SET name = ?2", [(file.copy, file.new) for file in files])
    return [file.copy for file in files]


def ask_again(con: sqlite3.Connection, copies_: Iterable[int]) -> None:
    with con:
        con.executemany("DELETE FROM kept_name WHERE copy_id = ?", [(copy,) for copy in copies_])


# ---- Renaming

def rename(con: sqlite3.Connection, settings: Config, work: int, names: Mapping[str, str], after: int = 0) -> Done:
    """Rename the files of one book. `names` has the new name of each copy, exactly as the reader saw them.

    `after` is an earlier try for this book: what that one renamed is undone together with this.
    """
    settle(con, settings)
    files = {str(file.copy): file for book in waiting(con, work, also_kept=True) for file in book.files}
    if not names or any(copy not in files or files[copy].new != name for copy, name in names.items()):
        raise AppError("The names have changed since this page was opened. Refresh the page and look at them again.")
    earlier = _batch(con, after) if after else {"work": work, "rows": [], "renamed": []}
    if earlier["work"] != work:
        raise AppError("The app didn't understand that. Refresh the page and try again.")
    rows, renamed, skipped = list(earlier["rows"]), list(earlier["renamed"]), []
    for copy, name in names.items():
        row, problem = _rename(con, settings, int(copy), name)
        if problem:
            skipped.append((files[copy].what, problem))
        else:
            rows.append(row)
            renamed.append(files[copy].what)
    with con:
        number = after or con.execute("INSERT INTO event_log (kind, work_id) VALUES ('renamed', ?)", (work,)).lastrowid
        assert number is not None
        _save_batch(con, number, rows, renamed, skipped)
    if len(renamed) > len(earlier["renamed"]):
        edits.work_out(con, work)
    return Done(number, renamed, skipped)


def done(con: sqlite3.Connection, number: int) -> Done:
    batch = _batch(con, number)
    return Done(number, batch["renamed"], [(what, problem) for what, problem in batch["skipped"]])


def undo(con: sqlite3.Connection, settings: Config, number: int) -> list[str]:
    """Give the files their old names back. Returns what went wrong: a problem for each file that keeps its new name."""
    settle(con, settings)
    batch, left, problems = _batch(con, number), [], []
    if not batch["rows"]:
        raise AppError("That was already undone.")
    for row, what in reversed(list(zip(batch["rows"], batch["renamed"], strict=True))):
        renamed = con.execute("SELECT r.*, c.path FROM renamed_file r JOIN copy c ON c.id = r.copy_id WHERE r.id = ?", (row,)).fetchone()
        if renamed is None or renamed["path"] != renamed["new_path"]:
            problem = "it was renamed or moved again since"
        else:
            _, problem = _rename(con, settings, renamed["copy_id"], os.path.basename(renamed["old_path"]))
        if problem:
            problems.append(problem)
            left.append((row, what))
    with con:
        _save_batch(con, number, [row for row, _ in reversed(left)], [what for _, what in reversed(left)], batch["skipped"])
    if len(left) < len(batch["rows"]) and batch["work"] is not None:
        edits.work_out(con, batch["work"])
    return problems


def _batch(con: sqlite3.Connection, number: int) -> dict[str, Any]:
    row = con.execute("SELECT work_id, detail FROM event_log WHERE id = ? AND kind = 'renamed'", (number,)).fetchone()
    if row is None:
        raise AppError("There's nothing to undo there.")
    return {"work": row["work_id"], **json.loads(row["detail"])}


def _save_batch(con: sqlite3.Connection, number: int, rows: list[int], renamed: list[str], skipped: Sequence[Sequence[str]]) -> None:
    con.execute("UPDATE event_log SET detail = ? WHERE id = ?", (json.dumps({"rows": rows, "renamed": renamed, "skipped": skipped}), number))


def _rename(con: sqlite3.Connection, settings: Config, copy: int, name: str) -> tuple[int, str]:
    """Returns the row in the list of renames, or why this file was skipped."""
    row = con.execute("SELECT * FROM copy WHERE id = ?", (copy,)).fetchone()
    root = Path(settings.library.root)
    if not root.is_dir():
        return 0, f"the library folder {root} can't be found"
    try:
        old = resolve_inside(root / row["path"], [root / source.path for source in settings.sources])
    except ValueError:
        return 0, "it isn't in one of your library folders"
    if not old.exists():
        return 0, "it isn't in its folder any more"
    if old.name.casefold() != os.path.basename(row["path"]).casefold():  # a link to somewhere else
        return 0, "it is only a link to another file"
    new, path = old.with_name(name), os.path.join(os.path.dirname(row["path"]), name)
    if new.parent != old.parent or len(name) > LONGEST_NAME or _longest(old, new) > max(LONGEST_PATH, _longest(old, old)):
        return 0, "the new name is too long"
    if new.exists() and not new.samefile(old):  # the same file when only capital letters change
        return 0, "there is already something with the new name in that folder"
    if con.execute("SELECT 1 FROM copy WHERE path = ? AND id <> ?", (path, copy)).fetchone():
        return 0, "the app remembers a missing file with the new name"
    with con:
        number = con.execute("INSERT INTO renamed_file (copy_id, old_path, new_path) VALUES (?, ?, ?)", (copy, row["path"], path)).lastrowid
    assert number is not None
    try:
        os.rename(old, new)  # on Windows this never overwrites
    except OSError as error:
        with con:
            con.execute("DELETE FROM renamed_file WHERE id = ?", (number,))
        if isinstance(error, FileExistsError):
            return 0, "there is already something with the new name in that folder"
        return 0, "it is open in another program, or Windows doesn't allow a change there" if isinstance(error, PermissionError) else "Windows couldn't rename it"
    _renamed(con, number)
    return number, ""


def _longest(old: Path, new: Path) -> int:
    """The length of the longest path, with everything in the folder, once `old` is called `new`."""
    inside = max((len(str(path)) - len(str(old)) for path in old.rglob("*")), default=0) if old.is_dir() else 0
    return len(str(new)) + inside


def _renamed(con: sqlite3.Connection, number: int) -> None:
    """The file has its new name. Now the app knows it under that name, as after a scan."""
    row = con.execute("SELECT copy_id, new_path FROM renamed_file WHERE id = ?", (number,)).fetchone()
    copy = con.execute("SELECT * FROM copy WHERE id = ?", (row["copy_id"],)).fetchone()
    name = os.path.basename(row["new_path"])
    folder = _is_folder(copy)
    book = parse(name if folder else os.path.splitext(name)[0])
    with con:
        copies.update(con, copy, {"path": row["new_path"]} | (from_name(book, "folder" if folder else "filename") if book else {}))
        con.execute("UPDATE renamed_file SET done = 1 WHERE id = ?", (number,))


def settle(con: sqlite3.Connection, settings: Config) -> None:
    """Finish the list after an interruption, such as a power cut: look on the disk whether those files were renamed."""
    root = Path(settings.library.root)
    rows = con.execute("SELECT r.*, c.path FROM renamed_file r JOIN copy c ON c.id = r.copy_id WHERE NOT r.done").fetchall()
    if not rows or not root.is_dir():
        return
    for row in rows:
        new = root / row["new_path"]
        if new.exists() and new.resolve().name == new.name and row["path"] in (row["old_path"], row["new_path"]):
            _renamed(con, row["id"])
        else:
            with con:
                con.execute("DELETE FROM renamed_file WHERE id = ?", (row["id"],))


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
