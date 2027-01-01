"""Everything known about a book moves when two books are joined, and comes back with Undo (UI-12, TRK-9).

The tables are read from the database itself. So a new one that is linked to a book fails here until `ROWS` has a row for it,
and then the other tests show whether joining, removing and undoing think of it.
"""
import json

import pytest
from builders import add_work
from test_elsewhere import all_rows

from epub_recommender import edits, elsewhere, names

ROWS = {  # an example for every table that is linked to a book. {0} is the book, and {1} is a third one
    "work_author": "INSERT INTO work_author (work_id, person_id, position) SELECT {0}, id, 1 FROM person",
    "copy": "INSERT INTO copy (work_id, medium, collection, path) VALUES ({0}, 'ebook', 'Kindle', 'z.epub')",
    "series": "INSERT INTO series (name, entry_work_id) VALUES ('Lantern', {0})",
    "reading_event": "INSERT INTO reading_event (work_id, kind, source) VALUES ({0}, 'finished', 'manual')",
    "profile": "INSERT INTO profile (work_id, data, model, prompt_version) VALUES ({0}, '{{}}', 'pretend', '1')",
    "event_log": "INSERT INTO event_log (work_id, kind) VALUES ({0}, 'undo')",
    "libib_row": "INSERT INTO libib_row (work_id, libib_id, data) VALUES ({0}, 'z', '{{}}')",
    "feedback": "INSERT INTO feedback (work_id, outcome) VALUES ({0}, 'never')",
    "number_suggestion": "INSERT INTO number_suggestion (work_id, service, number) VALUES ({0}, 'Wikidata', 2)",
    "work_description": "INSERT INTO work_description (work_id, source, text) VALUES ({0}, 'Open Library', 'A lamp.')",
    "list_item": "INSERT INTO list_item (work_id, list, place) VALUES ({0}, 'tbr', 1)",
    "correction": "INSERT INTO correction (work_id, field, value, was, base) VALUES ({0}, 'humor_level', '2', '1', '1')",
    "different_book": "INSERT INTO different_book VALUES ({0}, {1})",
    "read_elsewhere": "INSERT INTO read_elsewhere (work_id, came_from) VALUES ({0}, 'library')",
}
WORKED_OUT = {"omnibus_work"}  # every scan fills it again from the copies
LIBRARY = {"copy", "libib_row"}  # a book with one of these can't be removed


def links(con):
    """Every table and column that is linked to a book."""
    tables = [name for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {(table, row["from"]) for table in tables for row in con.execute(f"PRAGMA foreign_key_list({table})") if row["table"] == "work"}


def linked(con, work):
    """The tables that have something about this book."""
    return {table for table, column in links(con) if con.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (work,)).fetchone()}


@pytest.fixture
def known(con):
    """A book with something about it in all of these tables."""
    def known(tables):
        with con:
            names.add_person(con, "Doe, Ann")
            work, third = add_work(con, "Zarrow"), add_work(con, "Plumwick")
            for table in tables:
                con.execute(ROWS[table].format(work, third))
        assert linked(con, work) == set(tables)
        return work
    return known


def test_every_table_that_is_linked_to_a_book_is_tested_here(con):
    assert {table for table, _column in links(con)} == ROWS.keys() | WORKED_OUT


def test_joining_two_books_moves_everything_and_undo_puts_it_back(con, known):
    other = known(ROWS)
    with con:
        work = add_work(con, "Harbor")
        before = all_rows(con)
        kept = json.loads(json.dumps(edits._take_in(con, other, work)))  # it is saved as JSON until the undo
    assert linked(con, work) == set(ROWS) - {"work_author"} and not linked(con, other)  # the joined book keeps its own author
    with con:
        edits._let_go(con, kept, work)
    assert all_rows(con) == before and linked(con, other) == set(ROWS)


def test_removing_a_book_and_undo_puts_everything_back(con, known):
    tables = ROWS.keys() - LIBRARY
    work = known(tables)
    before = all_rows(con)
    change = elsewhere.remove(con, work)
    assert not linked(con, work)
    elsewhere.put_back(con, change)
    assert all_rows(con) == before and linked(con, work) == tables


@pytest.mark.parametrize("table", sorted(LIBRARY))
def test_a_book_from_the_library_is_never_removed(con, known, table):
    work = known(["read_elsewhere", table])
    with pytest.raises(elsewhere.AppError):
        elsewhere.remove(con, work)
