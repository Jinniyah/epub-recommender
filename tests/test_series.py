import json

import pytest
from builders import add_copy, add_row

from epub_recommender import catalog, names, series
from epub_recommender.common.csv_files import read_csv, write_csv
from epub_recommender.errors import AppError


@pytest.fixture
def path(tmp_path):
    return tmp_path / "series.csv"


@pytest.fixture
def add(con):
    def run(title, name=None, number=None, author="Doe, Ann", **values):
        count = con.execute("SELECT count(*) FROM copy").fetchone()[0]
        return add_copy(con, **{"path": f"{count}.epub", "title": title, "title_source": "filename", "author": author,
                                "series": name, "series_number": number,
                                "series_source": "filename" if name else None} | values)
    return run


@pytest.fixture
def scan(con, path):
    """What a scan does with the list. Returns the number of questions."""
    def run():
        series.apply_edits(con, path)
        catalog.update_works(con)
        series.place_works(con)
        return series.update_list(con, path)
    return run


@pytest.fixture
def edit(path, scan):
    """Change the rows of one series as a person would, then scan again."""
    def run(name, author="Doe, Ann", **cells):
        rows = read_csv(path)
        for row in rows:
            if (row[series.NAME], row[series.AUTHOR]) == (name, author):
                row.update({getattr(series, column): value for column, value in cells.items()})
        write_csv(path, series.COLUMNS, rows)
        return scan()
    return run


@pytest.fixture
def places(con):
    """Title -> (series, number)."""
    return lambda: {row[0]: (row[1], row[2]) for row in con.execute(
        "SELECT w.title, s.name, w.series_number FROM work w LEFT JOIN series s ON s.id = w.series_id")}


def listed(path):
    return {(row[series.NAME], row[series.AUTHOR]): row for row in read_csv(path)}


def test_spellings_that_differ_a_little_are_one_series(con, add, path, scan, places):
    add("One", "The Lantern Series", 1)
    add("Two", "Lantern", 2)
    add("Four", "Lantern", 4)
    add("Quillet", "Lantern")
    add("Ottermere")
    assert scan() == 0
    assert places() == {"One": ("The Lantern Series", 1), "Two": ("The Lantern Series", 2),
                        "Four": ("The Lantern Series", 4), "Quillet": ("The Lantern Series", None), "Ottermere": (None, None)}
    [row] = read_csv(path)
    assert (row[series.BOOKS], row[series.NUMBERS]) == ("4", "1-2, 4, 1 unknown")


def test_an_unknown_number_is_filled_from_another_copy_or_libib(con, add, scan, places):
    add("One", "Lantern")
    add("One", "Lantern", 1, series_source="folder")
    add("Two", "Lantern")
    add("Three")
    for number, title in ((2, "Two"), (3, "Three")):
        add_row(con, "libib_row", libib_id=title, data=json.dumps(
            {"title": title, "creators": "Ann Doe", "last_name": "Doe", "group": "Lantern", "notes": f"Series 0{number}"}))
    scan()
    assert places() == {"One": ("Lantern", 1), "Two": ("Lantern", 2), "Three": ("Lantern", 3)}
    sources = [row[0] for row in con.execute("SELECT series_number_source FROM work ORDER BY id")]
    assert sources == ["folder", "libib", "libib"]


def test_a_number_from_another_series_is_never_used(add, scan, places):
    add("One", "Lantern")
    add("One", "Plumwick", 7, series_source="libib")
    scan()
    assert places()["One"] == ("Lantern", None)


def test_what_was_set_by_hand_stays(con, add, scan, places):
    add("One", "Lantern", 1)
    add("Two", "Lantern", 2)
    scan()
    con.execute("UPDATE work SET series_number = 9, series_number_source = 'manual' WHERE title = 'One'")
    con.execute("UPDATE work SET series_id = NULL, series_number = NULL, series_source = 'manual' WHERE title = 'Two'")
    scan()
    assert places() == {"One": ("Lantern", 9), "Two": (None, None)}


def test_two_authors_with_the_same_series_name_have_two_series_until_joined(con, add, scan, edit, places):
    add("One", "Lantern", 1)
    add("Two", "Lantern", 2)
    add("Zarrow", "Lantern", 1, author="Roe, Bo")
    assert scan() == 1
    assert con.execute("SELECT count(DISTINCT series_id) FROM work").fetchone()[0] == 2
    assert edit("Lantern", "Roe, Bo", ANSWER="same") == 0
    assert con.execute("SELECT count(DISTINCT series_id) FROM work").fetchone()[0] == 1


def test_co_authors_share_a_series(con, add, scan):
    add("One", "Lantern", 1, author="Roe, Bo")
    add("Two", "Lantern", 2, author="Doe, Ann")
    add("Three", "Lantern", 3, author="Doe, Ann; Roe, Bo")
    assert scan() == 0
    assert con.execute("SELECT count(DISTINCT series_id) FROM work").fetchone()[0] == 1


def test_same_joins_two_names_and_no_separates_them_again(add, path, scan, edit, places):
    add("One", "Lantern", 1)
    add("Two", "Lantern", 2)
    add("Three", "Lanterns", 3)
    assert scan() == 1
    assert listed(path)["Lanterns", "Doe, Ann"][series.SUGGESTION] == "Lantern"
    assert edit("Lanterns", ANSWER="Same") == 0
    assert places()["Three"] == ("Lantern", 3)
    assert edit("Lanterns", ANSWER="no") == 0
    assert places()["Three"] == ("Lanterns", 3)
    assert scan() == 0


def test_no_isnt_asked_again(add, scan, edit, places):
    add("One", "Lantern", 1)
    add("Two", "Lanterns", 2)
    scan()
    assert edit("Lanterns", ANSWER="no") == 0
    assert places() == {"One": ("Lantern", 1), "Two": ("Lanterns", 2)}


def test_a_part_of_a_universe_keeps_its_own_numbers(con, add, path, scan, edit, places):
    add("One", "Lantern", 1)
    add("Two", "Lantern", 2)
    add("Dusk", "Lantern Nights", 1)
    add("Dusk", "Lantern", 3, series_source="folder")
    scan()
    assert edit("Lantern Nights", ANSWER="part") == 0
    assert places()["Dusk"] == ("Lantern Nights", 1)
    assert listed(path)["Lantern Nights", "Doe, Ann"][series.PART_OF] == "Lantern"
    edit("Lantern Nights", PART_OF="")
    assert listed(path)["Lantern Nights", "Doe, Ann"][series.PART_OF] == ""


def test_a_book_in_no_series_is_placed_in_the_universe_by_its_reading_order(con, add, path, scan, edit, places):
    add("One", "Lantern", 1, order_code="AB", order_number=1)
    add("Between", order_code="AB", order_number=2)
    add("Dusk", "Plumwick", 1, order_code="AB", order_number=3)
    scan()
    assert places()["Between"] == (None, None)
    edit("Lantern", PART_OF="The Shires")
    edit("Plumwick", PART_OF="The Shires")
    assert places()["Between"] == ("The Shires", None)
    assert [row[0] for row in con.execute("SELECT title FROM work ORDER BY order_number")] == ["One", "Between", "Dusk"]
    assert ("The Shires", "Doe, Ann") in listed(path)  # so it can have a book to start with


def test_the_book_to_start_with_can_be_in_a_part_of_the_series(con, add, path, scan, edit):
    add("One", "Lantern", 1)
    add("Dusk", "Plumwick", 1)
    scan()
    edit("Plumwick", PART_OF="Lantern")
    edit("Lantern", START="dusk")
    assert listed(path)["Lantern", "Doe, Ann"][series.START] == "Dusk"
    edit("Lantern", START="")
    assert listed(path)["Lantern", "Doe, Ann"][series.START] == ""


def test_a_preferred_name_can_be_new_or_that_of_another_series(add, scan, edit, places):
    add("One", "Lantern", 1)
    add("Two", "Plumwick", 2)
    scan()
    edit("Lantern", PREFERRED="Lamplight")
    assert places()["One"] == ("Lamplight", 1)
    edit("Plumwick", PREFERRED="Lamplight")
    assert places()["Two"] == ("Lamplight", 2)


@pytest.mark.parametrize("cells,message", [
    ({"ANSWER": "maybe"}, "must be same, part or no"),
    ({"PREFERRED": "Lam?light"}, "CSV UTF-8"),
    ({"START": "Dusk"}, "isn't the title of a book in that series"),
    ({"PART_OF": "Lantern"}, "part of itself"),
])
def test_an_unclear_edit_changes_nothing(con, add, scan, edit, cells, message):
    add("One", "Lantern", 1)
    add("Dusk", "Plumwick", 1)
    scan()
    before = list(con.iterdump())
    with pytest.raises(AppError, match=message):
        edit("Lantern", **cells)
    assert list(con.iterdump()) == before


def test_a_merge_keeps_the_parts_and_the_start_of_both(con, add):
    big, small, part = (names.add_series(con, name) for name in ("Lantern", "Lanterns", "Plumwick"))
    add("One")
    catalog.update_works(con)
    con.execute("UPDATE series SET parent_id = ? WHERE id IN (?, ?)", (small, part, big))
    con.execute("UPDATE series SET entry_work_id = 1 WHERE id = ?", (small,))
    series.merge(con, small, big)
    rows = [tuple(row) for row in con.execute("SELECT id, parent_id, entry_work_id FROM series ORDER BY id")]
    assert rows == [(big, None, 1), (part, big, None)]


def test_joining_two_author_names_joins_their_series_of_one_name(con, add, scan):
    add("One", "Lantern", 1, author="Roe, Ben")
    add("Two", "Lantern", 2)
    assert scan() == 1
    names.merge_people(con, names.find_person(con, "Roe, Ben"), names.find_person(con, "Doe, Ann"))
    assert scan() == 0
    assert con.execute("SELECT count(DISTINCT series_id), count(*) FROM work").fetchone()[:] == (1, 2)


def test_a_series_without_books_leaves_the_list(con, add, path, scan):
    add("One", "Lantern", 1)
    scan()
    con.execute("UPDATE copy SET series = 'Plumwick'")
    scan()
    assert [name for name, _author in listed(path)] == ["Plumwick"]


def test_a_repeated_scan_changes_nothing(con, add, scan):
    add("One", "Lantern", 1, author="Doe, Ann; Roe, Bo")
    add("Two", "Lanterns", order_code="AB", order_number=2)
    scan()
    before = list(con.iterdump())
    scan()
    assert list(con.iterdump()) == before
