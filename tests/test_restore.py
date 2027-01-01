"""Going back to an earlier backup. Every database and file here is made up, in a temporary folder."""
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import date

import pytest
from builders import add_copy, add_row, add_work, correct, make_epub

from epub_recommender import catalog, db, export, history, renames, restore, scanner, spending, wish_list
from epub_recommender.cli import main
from epub_recommender.common.csv_files import read_csv
from epub_recommender.config import Library, Source
from epub_recommender.errors import AppError

TODAY = date(2998, 3, 4)
BOOKS = (Source("Books", "Books", "ebook", "normal", "Main"),)


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "data" / "library.db"
    db.migrate(path)
    return path


@pytest.fixture
def change(database):
    """Do something with the database, as one visit to the app."""
    def change(action, *values, **named):
        with closing(db.connect(database)) as con:
            result = action(con, *values, **named)
            con.commit()
            return result
    return change


def everything(path):
    """All rows of the reader's own tables."""
    with closing(sqlite3.connect(path)) as con:
        return {table: con.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
                for table in ("work", "reading_event", "list_item", "wish_list", "correction", "renamed_file")}


def leftovers(database):
    return [path.name for path in database.parent.glob("*") if path.is_file() and path != database]


def test_history_lists_and_corrections_come_back_and_what_was_there_is_kept(database, change):
    read, wanted = change(add_work, "Harbor"), change(add_work, "Quillet")
    change(add_copy, work_id=wanted, path="1.epub")
    change(history.change, read, "loved", TODAY)
    change(history.change, wanted, "tbr", TODAY)
    change(wish_list.add, "Plumwick", "Ann Doe", False, TODAY)
    change(correct, read, title="Harbour")
    first, backup = everything(database), db.backup(database, 7)
    change(history.change, read, "unread", TODAY)
    change(history.change, wanted, "reading", TODAY)
    change(wish_list.add, "Zarrow", "", False, TODAY)
    change(lambda con: con.execute("DELETE FROM correction"))
    later = everything(database)

    done = restore.restore(database, backup)
    assert everything(database) == first and not leftovers(database)
    assert not done.damaged and everything(done.before) == later
    assert db.backup(database, 1) and done.before.exists()  # the daily cleanup leaves it alone

    restore.restore(database, done.before)
    assert everything(database) == later


def test_a_restore_is_refused_while_the_app_has_the_database_open(database, change):
    change(add_work, "Harbor")
    backup = db.backup(database, 7)
    change(add_work, "Quillet")
    before = everything(database)
    with closing(db.connect(database)) as app:
        app.execute("SELECT count(*) FROM work").fetchone()
        with pytest.raises(AppError, match="using the database"):
            restore.restore(database, backup)
    assert everything(database) == before and not leftovers(database)
    assert not list(backup.parent.glob("*before-restore*"))


@pytest.mark.parametrize("damage, message", [
    (lambda path: path.write_bytes(b"not a database" * 1000), "damaged"),
    (lambda path: _set_version(path, 9999), "newer version"),
    (lambda path: path.write_bytes(b""), "empty"),
])
def test_a_backup_that_cant_be_used_is_refused_and_nothing_changes(database, change, damage, message):
    change(add_work, "Harbor")
    backup = db.backup(database, 7)
    damage(backup)
    before = everything(database)
    with pytest.raises(AppError, match=message):
        restore.restore(database, backup)
    assert everything(database) == before and not leftovers(database)


def test_a_problem_while_filling_the_new_database_never_calls_the_present_one_damaged(database, change, monkeypatch):
    change(add_work, "Harbor")
    backup = db.backup(database, 7)
    before = everything(database)

    def fail(*args):
        raise sqlite3.IntegrityError
    monkeypatch.setattr(renames, "carry_over", fail)
    with pytest.raises(sqlite3.IntegrityError):
        restore.restore(database, backup)
    assert everything(database) == before and not leftovers(database)
    assert list(backup.parent.iterdir()) == [backup]


def test_what_the_ai_cost_since_the_backup_still_counts(database, change):
    def pay(con, cost):
        add_row(con, "cost_log", purpose="profile", provider="openai", model="pretend", tokens_in=1, tokens_out=1, cost_usd=cost)
    change(pay, 0.25)
    backup = db.backup(database, 7)
    change(pay, 0.25)  # the same again, within the same second
    change(pay, 0.5)
    done = restore.restore(database, backup)
    assert change(spending.this_month) == 1
    change(pay, 2)
    restore.restore(database, done.before)
    assert change(spending.this_month) == 3


def _set_version(path, number):
    with closing(sqlite3.connect(path)) as con:
        con.execute(f"PRAGMA user_version = {number}")


def test_a_backup_from_an_older_version_is_brought_up_to_date(tmp_path, database):
    some = tmp_path / "some_migrations"
    some.mkdir()
    for file in sorted(db.MIGRATIONS.glob("*.sql"))[:9]:
        (some / file.name).write_bytes(file.read_bytes())
    backup = tmp_path / "old.db"
    db.migrate(backup, some)
    with closing(db.connect(backup)) as con, con:
        add_work(con, "Harbor")
    restore.restore(database, backup)
    assert db.is_current(database) and len(everything(database)["work"]) == 1


def test_a_damaged_database_is_replaced_and_its_remains_are_kept(database, change):
    change(add_work, "Harbor")
    good, backup = everything(database), db.backup(database, 7)
    for end in ("", "-wal", "-shm"):
        database.with_name(database.name + end).write_bytes(b"remains" * 1000)
    done = restore.restore(database, backup)
    assert done.damaged and done.before.read_bytes() == b"remains" * 1000
    assert everything(database) == good and not leftovers(database)


def test_a_deleted_database_comes_back(database, change):
    change(add_work, "Harbor")
    good, backup = everything(database), db.backup(database, 7)
    database.unlink()
    assert restore.restore(database, backup).before is None
    assert everything(database) == good


# ---- Files that were renamed after the backup

OLD, MIDDLE, NEW = (os.path.join("Books", f"Doe, Ann — {title}.epub") for title in ("Harbor", "Harbour", "Zarrow"))


@pytest.fixture
def scan(tmp_path, change):
    (tmp_path / "library" / "Books").mkdir(parents=True)

    def scan():
        change(lambda con: (scanner.scan(con, Library(str(tmp_path / "library")), BOOKS, now=time.time() + 9999),
                            catalog.update_works(con)))
    return scan


def rename(change, root, old, new):
    """As the app does it after an OK."""
    def both(con):
        copy = con.execute("SELECT id FROM copy WHERE path = ?", (old,)).fetchone()[0]
        number = add_row(con, "renamed_file", copy_id=copy, old_path=old, new_path=new)
        os.rename(root / old, root / new)
        renames._renamed(con, number)
    change(both)


@pytest.mark.parametrize("readable", [True, False])
def test_a_file_renamed_after_the_backup_keeps_its_history(tmp_path, database, change, scan, readable):
    root = tmp_path / "library"
    make_epub(root / OLD, title="Harbor", author="Ann Doe")
    scan()
    change(history.change, 1, "loved", TODAY)
    backup = db.backup(database, 7)
    rename(change, root, OLD, MIDDLE)
    rename(change, root, MIDDLE, NEW)
    if not readable:  # then the scan finds the file by its size and time
        for end in ("-wal", "-shm"):
            database.with_name(database.name + end).unlink(missing_ok=True)
        database.write_bytes(b"remains" * 1000)
    restore.restore(database, backup)
    scan()
    with closing(db.connect(database)) as con:
        assert [tuple(row) for row in con.execute("SELECT path, status, work_id FROM copy")] == [(NEW, "present", 1)]
        assert history.readings(con)[1].status == "read"
        renames.save_list(con, tmp_path / "list.csv")
    old_names = [row["old_name"] for row in read_csv(tmp_path / "list.csv")]
    assert old_names == ([os.path.basename(path) for path in (OLD, MIDDLE)] if readable else [])


def test_old_names_of_files_added_after_the_backup_are_counted(tmp_path, database, change, scan):
    backup = db.backup(database, 7)
    make_epub(tmp_path / "library" / OLD, title="Harbor", author="Ann Doe")
    scan()
    rename(change, tmp_path / "library", OLD, NEW)
    assert restore.restore(database, backup).forgotten == 1


def test_a_new_name_that_was_another_books_in_the_backup_never_merges_the_two(tmp_path, database, change, scan):
    root = tmp_path / "library"
    first, second, moved = (os.path.join("Books", f"Doe, Ann — {title}.epub") for title in ("Harbor", "Quillet", "Quillet (2)"))
    make_epub(root / first, title="Harbor", author="Ann Doe")
    make_epub(root / second, title="Quillet, longer", author="Ann Doe")
    scan()
    change(history.change, 1, "loved", TODAY)
    change(history.change, 2, "didnt_finish", TODAY)
    backup = db.backup(database, 7)
    os.rename(root / second, root / moved)
    scan()
    rename(change, root, first, second)
    last = os.path.join("Books", "Doe, Ann — Zarrow.epub")
    rename(change, root, second, last)
    assert restore.restore(database, backup).forgotten == 2
    scan()
    with closing(db.connect(database)) as con:
        present = {tuple(row) for row in con.execute("SELECT path, work_id FROM copy WHERE status = 'present'")}
        known = history.readings(con)
    assert present == {(last, 1), (moved, 2)}
    assert (known[1].rating, known[2].status) == (5, "didnt_finish")


# ---- The commands

@pytest.fixture
def command(database, monkeypatch, capsys):
    """Run a command and type these answers. Returns whether it worked, and what it said."""
    monkeypatch.setattr(db, "DATABASE_PATH", database)

    def command(name, *typed):
        answers = iter(typed)

        def answer(question):
            print(question)
            try:
                return next(answers)
            except StopIteration:
                raise EOFError from None
        monkeypatch.setattr("builtins.input", answer)
        code = main([name])
        said = capsys.readouterr()
        return code == 0, said.out + said.err
    return command


def test_the_restore_command_shows_what_is_in_each_backup_and_asks_twice(database, change, command):
    assert command("restore") == (False, "There are no backups yet. The app makes one every day that you open it.\n")
    work = change(add_work, "Harbor")
    change(history.change, work, "read", TODAY)
    db.backup(database, 7)
    (database.parent / "backups" / "library-mine.db").write_bytes(b"remains" * 1000)
    change(add_work, "Quillet")
    later = everything(database)
    for typed in ((), ("",), ("2",), ("2", "no"), ("1", "")):
        worked, said = command("restore", *typed)
        assert worked and "Nothing was changed." in said
    assert "1 books, 1 with reading history" in said and "damaged  (library-mine.db)" in said
    assert command("restore", "7")[0] is False and command("restore", "x")[0] is False
    assert everything(database) == later

    place = next(line for line in said.splitlines() if "1 with reading history" in line).split(".")[0].strip()
    worked, said = command("restore", place, "YES")
    assert worked and "run.bat scan" in said and "before-restore" in said
    assert len(everything(database)["work"]) == 1


def test_looking_at_the_backups_changes_nothing_beside_them(database, command):
    db.backup(database, 7)
    before = sorted(path.name for path in (database.parent / "backups").iterdir())
    command("restore")
    assert sorted(path.name for path in (database.parent / "backups").iterdir()) == before


def test_the_export_has_everything_the_reader_said_with_title_and_author(database, change, command):
    def fill(con):
        harbor, quillet = add_work(con, "=Harbor"), add_work(con, "Quillet")
        person = add_row(con, "person", name="Doe, Ann")
        add_row(con, "work_author", work_id=harbor, person_id=person, position=1)
        add_copy(con, work_id=quillet, path="1.epub")
        add_row(con, "reading_event", work_id=harbor, kind="finished", date="2998", rating=4.5, source="manual")
        history.change(con, quillet, "tbr", TODAY)
        wish_list.add(con, "Plumwick", "", False, TODAY)
        correct(con, harbor, number=2.0, authors=["Doe, Ann"])
        search = add_row(con, "search", request="a harbor", interpretation=json.dumps({}))
        kept = add_row(con, "feedback", search_id=search, work_id=quillet, outcome="not_today", typed_reason="-too slow")
        add_row(con, "feedback_reason", feedback_id=kept, trait="pacing", wants="more", level=1, given="typed", removed_at="2998-01-01")
        add_row(con, "feedback", search_id=search, work_id=harbor, outcome="never", carry_forward=0)
        add_row(con, "feedback", search_id=search, work_id=harbor, outcome="never", undone_at="2998-01-01")
    change(fill)
    worked, said = command("export")
    assert worked and "2 rows in corrections.csv" in said and "Nothing was sent" in said
    [folder] = (database.parent / "export").iterdir()
    files = {path.name: read_csv(path) for path in folder.iterdir()}
    assert files.keys() == {*export.COLUMNS, "wish_list.csv"}
    [read] = files["reading_history.csv"]
    assert (read["title"], read["author"], read["what"], read["date"], read["stars"]) == ("=Harbor", "Ann Doe", "read", "2998", "4.5")
    assert "'=Harbor" in (folder / "reading_history.csv").read_text(encoding="utf-8-sig")  # a spreadsheet doesn't run it
    assert files["tbr.csv"] == [{"place": "1", "title": "Quillet", "author": ""}]
    assert files["wish_list.csv"][0]["title"] == "Plumwick"
    assert {(row["field"], row["yours"]) for row in files["corrections.csv"]} == {("number", "2"), ("authors", "Ann Doe")}
    assert [(row["title"], row["reason"], row["your_words"], row["remember"], row["forgotten_at"])
            for row in files["why_it_didnt_fit.csv"]] == [
        ("Quillet", "too slow", "-too slow", "yes", "2998-01-01"), ("=Harbor", "", "", "no", "")]
