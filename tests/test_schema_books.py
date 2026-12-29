"""Rules the database itself keeps for works and copies (ADR-003)."""
import sqlite3

import pytest
from builders import add_copy, add_work


def test_work_ids_are_never_reused(con):
    old = add_work(con)
    con.execute("DELETE FROM work WHERE id = ?", (old,))
    assert add_work(con) != old


def test_renaming_a_work_or_moving_its_file_keeps_the_same_ids(con):
    work = add_work(con, "Quiett", author_key="ana doe")
    copy = add_copy(con, work_id=work, path="Main/quiett.epub")
    con.execute("UPDATE work SET title = 'Quiet', title_key = 'quiet' WHERE id = ?", (work,))
    con.execute("UPDATE copy SET path = 'Main/quiet.epub' WHERE id = ?", (copy,))
    assert tuple(con.execute("SELECT id, work_id FROM copy").fetchone()) == (copy, work)


def test_a_work_can_have_no_copies_and_a_copy_can_wait_for_its_work(con):
    add_work(con)
    copy = con.execute("SELECT * FROM copy WHERE id = ?", (add_copy(con, path="a.epub"),)).fetchone()
    assert (copy["work_id"], copy["status"], copy["version_kind"]) == (None, "present", "original")


def test_a_work_with_copies_cannot_be_deleted(con):
    work = add_work(con)
    add_copy(con, work_id=work, path="a.epub")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("DELETE FROM work WHERE id = ?", (work,))


def test_a_series_position_can_be_unknown(con):
    add_copy(con, path="a.epub", series="River")
    assert con.execute("SELECT series_number FROM copy").fetchone()[0] is None


def test_deleting_an_original_keeps_the_cleaned_copy(con):
    original = add_copy(con, path="a.epub")
    cleaned = add_copy(con, path="b.epub", version_kind="cleaned", derived_from_copy_id=original)
    con.execute("DELETE FROM copy WHERE id = ?", (original,))
    assert tuple(con.execute("SELECT id, derived_from_copy_id FROM copy").fetchone()) == (cleaned, None)


@pytest.mark.parametrize("values", [
    {},  # neither a file nor a Libib entry
    {"path": "A.EPUB"},  # the same file: Windows ignores case
    {"path": "b.epub", "medium": "vinyl"},
    {"path": "b.epub", "status": "lost"},
    {"path": "b.epub", "version_kind": "strict"},
    {"path": "b.epub", "work_id": 99},
    {"path": "b.epub", "title": "Quiet", "title_source": "guess"},
    {"path": "b.epub", "series_number": 1},  # a position in no series
    {"path": "b.epub", "series": "River", "series_number": "ZZ"},
])
def test_copies_that_break_a_rule_are_refused(con, values):
    add_copy(con, path="a.epub")
    with pytest.raises(sqlite3.IntegrityError):
        add_copy(con, **values)


def test_unknown_work_types_are_refused(con):
    with pytest.raises(sqlite3.IntegrityError):
        add_work(con, work_type="poem")
