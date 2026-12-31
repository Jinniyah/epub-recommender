import sqlite3
from contextlib import closing

import pytest

from epub_recommender import db
from epub_recommender.errors import AppError


@pytest.fixture
def migrations(tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "001_books.sql").write_text("CREATE TABLE book (id INTEGER PRIMARY KEY, title TEXT);", encoding="utf-8")
    return folder


@pytest.fixture
def database(tmp_path, migrations):
    path = tmp_path / "data" / "test.db"
    db.prepare(path, 3, migrations)
    add_book(path, "Quiet")
    return path


def add_book(path, title):
    with closing(db.connect(path)) as connection, connection:
        connection.execute("INSERT INTO book (title) VALUES (?)", (title,))


def titles(path):
    with closing(sqlite3.connect(path)) as connection:
        return [row[0] for row in connection.execute("SELECT title FROM book ORDER BY id")]


def version(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("PRAGMA user_version").fetchone()[0]


def backups(path):
    return sorted((path.parent / "backups").glob("*"))


def test_new_database_uses_wal_and_records_its_version(database):
    with closing(db.connect(database)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert version(database) == 1


def test_foreign_keys_are_enforced_on_every_connection(database):
    with closing(db.connect(database)) as connection:
        connection.execute("CREATE TABLE copy (book_id INTEGER REFERENCES book(id))")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO copy VALUES (999)")


def test_only_new_migrations_run_and_data_is_kept(database, migrations):
    (migrations / "002_rating.sql").write_text("ALTER TABLE book ADD COLUMN rating INTEGER;", encoding="utf-8")
    db.prepare(database, 3, migrations)
    db.prepare(database, 3, migrations)  # a second start changes nothing
    assert version(database) == 2
    assert titles(database) == ["Quiet"]


def test_failed_migration_leaves_the_database_as_it_was(database, migrations):
    (migrations / "002_bad.sql").write_text("DELETE FROM book; CREATE TABLE extra (id); NOT SQL;", encoding="utf-8")
    with pytest.raises(sqlite3.Error):
        db.migrate(database, migrations)
    assert version(database) == 1
    assert titles(database) == ["Quiet"]
    with closing(sqlite3.connect(database)) as connection:
        assert not connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'extra'").fetchone()


@pytest.mark.parametrize("name", ["001_again.sql", "003_gap.sql"])
def test_repeated_or_skipped_migration_numbers_are_refused(database, migrations, name):
    (migrations / name).write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(ValueError, match="without gaps or repeats"):
        db.migrate(database, migrations)


def test_database_from_a_newer_app_is_refused(database, migrations):
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("PRAGMA user_version = 9")
    with pytest.raises(AppError, match="newer version"):
        db.migrate(database, migrations)


def test_backup_is_taken_before_migrating(database, migrations):
    (migrations / "002_wipe.sql").write_text("DELETE FROM book;", encoding="utf-8")
    db.prepare(database, 3, migrations)
    assert titles(database) == []
    assert titles(backups(database)[-1]) == ["Quiet"]


def test_backup_includes_changes_still_in_the_wal(database):
    with closing(db.connect(database)) as open_connection:
        with open_connection:
            open_connection.execute("INSERT INTO book (title) VALUES ('Loud')")
        assert titles(db.backup(database, 3)) == ["Quiet", "Loud"]


def test_one_backup_a_day_is_kept_and_a_busy_day_never_pushes_out_the_older_ones(database):
    folder = database.parent / "backups"
    folder.mkdir()
    days = [folder / f"test-2001020{day}-120000-000000.db" for day in (1, 2, 3)]
    for day in days:
        day.write_bytes(b"synthetic")
    for title in ("Loud", "Louder"):
        add_book(database, title)
        newest = db.backup(database, 3)
    assert backups(database) == [*days[1:], newest]
    assert titles(newest) == ["Quiet", "Loud", "Louder"]


def test_copies_the_reader_made_are_kept_and_dont_count(database):
    folder = database.parent / "backups"
    folder.mkdir()
    own = [folder / f"test-before-change-{number}.db" for number in range(2)]
    for copy in own:
        copy.write_bytes(b"synthetic")
    automatic = db.backup(database, 1)
    assert backups(database) == [automatic, *own]


def test_damaged_database_never_replaces_a_good_backup(database):
    good = db.backup(database, 1)
    database.write_bytes(b"not a database" * 1000)
    with pytest.raises(AppError, match="damaged"):
        db.backup(database, 1)
    assert backups(database) == [good]
    assert titles(good) == ["Quiet"]


def test_locked_database_fails_promptly_and_keeps_earlier_backups(database, monkeypatch):
    good = db.backup(database, 1)
    with closing(sqlite3.connect(database, isolation_level=None)) as other:
        other.execute("PRAGMA journal_mode = DELETE")
        other.execute("BEGIN EXCLUSIVE")
        connect = sqlite3.connect
        monkeypatch.setattr(db.sqlite3, "connect", lambda path, timeout=0: connect(path, timeout=0))
        with pytest.raises(sqlite3.OperationalError):
            db.backup(database, 1)
        monkeypatch.undo()
    assert backups(database) == [good]
