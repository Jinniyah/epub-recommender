"""The file with corrections for Libib. Everything in the rows is made up."""
import json

import pytest
from builders import add_row, add_work

from epub_recommender import corrections, libib_changes, names
from epub_recommender.common.csv_files import read_csv
from epub_recommender.errors import AppError

ROW = {"item_type": "book", "ean_isbn13": "9780000000002", "title": "Quiet Lake (Lantern)", "creators": "Ann Doe", "group": "Lantern",
       "notes": "Lantern 2\nFound in: a box", "tags": "paperback"}


@pytest.fixture
def add(con):
    """A book with these corrections and rows in Libib. Returns its ID."""
    def add(changes, *rows, title="Quiet Lake", series="Lantern", number=2):
        with con:
            place = names.add_series(con, series) if series else None
            work = add_work(con, title, series_id=place, series_number=number)
            corrections.replace(con, work, {field: {"value": value, "was": "before", "base": "before", "base_source": None,
                                                    "changed_at": "2998-01-01T00:00:00Z"}
                                            for field, value in changes.items()})
            for place, row in enumerate(rows):
                add_row(con, "libib_row", libib_id=f"{work}-{place}", work_id=work, data=json.dumps(row))
        return work
    return add


def rows_of(con, work):
    return [{name: row[name] for name in ("title", "creators", "group", "notes")} for row in libib_changes.entries(con)[work].rows]


@pytest.mark.parametrize(("changes", "place", "expected"), [
    ({"title": "Quillet"}, {}, {"title": "Quillet"}),
    ({"authors": ["Doe, Ann", "Roe, Bo"]}, {}, {"creators": "Ann Doe, Bo Roe"}),
    ({"number": 3.5}, {"number": 3.5}, {"notes": "Lantern 3.5\nFound in: a box"}),
    ({"number": None}, {"number": None}, {"notes": "Found in: a box"}),
    ({"series": "Plumwick", "number": 2}, {"series": "Plumwick"}, {"group": "Plumwick", "notes": "Plumwick 2\nFound in: a box"}),
    ({"series": "", "number": None}, {"series": None, "number": None}, {"group": "", "notes": "Found in: a box"}),
])
def test_only_the_corrected_columns_change(con, add, changes, place, expected):
    work = add(changes, ROW, **place)
    assert rows_of(con, work) == [{name: ROW[name] for name in ("title", "creators", "group", "notes")} | expected]


@pytest.mark.parametrize(("notes", "expected"), [
    ("", "Lantern 3"), ("Lantern", "Lantern 3"), ("Signed by the author", "Lantern 3\nSigned by the author"),
    ("Found in: Zarrow 4\nA gift", "Lantern 3\nFound in: Zarrow 4\nA gift"),
])
def test_other_notes_are_never_lost(con, add, notes, expected):
    [row] = rows_of(con, add({"number": 3}, ROW | {"notes": notes}, number=3))
    assert row["notes"] == expected


@pytest.mark.parametrize(("changes", "rows", "why"), [
    ({"title": "Quillet"}, [], "isn't in Libib"),
    ({"title": "Quillet"}, [ROW | {"ean_isbn13": ""}], "no ISBN or barcode"),
    ({"authors": ["Doe, Ann"], "number": 2}, [ROW], "already has it"),
    ({"title": "-30-"}, [ROW], "run as a formula"),
    ({"title": "=1+1"}, [ROW], "run as a formula"),
    ({"title": "Quillet"}, [ROW | {"notes": "- a gift"}], "run as a formula"),
])
def test_a_book_that_is_left_out_says_why(con, add, tmp_path, changes, rows, why):
    work = add(changes, *rows)
    entry = libib_changes.entries(con)[work]
    assert entry.rows == [] and why in entry.why_not
    with pytest.raises(AppError, match="no file was saved"):
        libib_changes.save(con, tmp_path / "libib.csv")
    assert not (tmp_path / "libib.csv").exists()


def test_a_book_that_was_removed_from_libib_is_not_added_again(con, add):
    work = add({"title": "Quillet"}, ROW)
    add_row(con, "libib_row", libib_id="later", data="{}", imported_at="2999-01-01T00:00:00Z")
    assert "isn't in Libib" in libib_changes.entries(con)[work].why_not


def test_no_text_in_the_file_gets_an_apostrophe(con, add, tmp_path):
    add({"title": "Quillet"}, ROW, ROW | {"notes": "@home"}, title="Quillet")
    libib_changes.save(con, tmp_path / "libib.csv")
    assert "'" not in (tmp_path / "libib.csv").read_text(encoding="utf-8-sig") and len(read_csv(tmp_path / "libib.csv")) == 1


def test_ratings_and_descriptions_do_not_go_to_libib(con, add):
    add({"violence": 2, "description": "Made up."}, ROW)
    assert libib_changes.entries(con) == {}


def test_one_book_can_be_saved_first_and_every_edition_goes_along(con, add, tmp_path):
    add({"title": "Quillet"}, ROW, ROW | {"ean_isbn13": "", "upc_isbn10": "0000000000"}, title="Quillet")
    add({"title": "Zarrow"}, ROW, title="Zarrow")
    file = tmp_path / "data" / libib_changes.FILE
    assert libib_changes.save(con, file, only_first=True) == ["Quillet"]
    assert [(row["title"], row["ean_isbn13"], row["upc_isbn10"])
            for row in read_csv(file)] == [("Quillet", "9780000000002", ""), ("Quillet", "", "0000000000")]
    assert libib_changes.save(con, file) == ["Quillet", "Zarrow"]
    assert len(read_csv(file)) == 3 and set(read_csv(file)[0]) == set(libib_changes.COLUMNS)
