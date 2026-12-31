from datetime import date

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import catalog, names, series, wish_list
from epub_recommender.common.csv_files import read_csv
from epub_recommender.errors import AppError

DAY = date(2001, 2, 3)


@pytest.fixture
def wish(con):
    return lambda title, author="Ann Doe", read=False: wish_list.add(con, title, author, read, DAY)


@pytest.fixture
def named(con):
    return lambda: [item["name"] for item in wish_list.items(con)]


@pytest.fixture
def own(con):
    """Add an owned book by Ann Doe. Returns its work ID."""
    def own(title, status="present", **values):
        copy = {name: values.pop(name) for name in list(values) if name.startswith("series_last")}
        work = add_work(con, title, **values)
        add_copy(con, work_id=work, path=str(work), status=status, **({"series": "Any", "series_number": 1} | copy if copy else {}))
        add_row(con, "work_author", work_id=work, person_id=names.add_person(con, "Doe, Ann"))
        return work
    return own


@pytest.fixture
def place(con):
    """Wish for a book of a series of which only the number is known."""
    def place(series, number):
        return add_row(con, "wish_list", series_id=series, series_number=number, place=1, added_on="2001-02-03")
    return place


def test_a_new_book_goes_on_top_and_the_order_can_be_changed(con, wish, named):
    first, _second, third = wish("Harbor"), wish("Quillet"), wish("Zarrow")
    assert named() == ["Zarrow", "Quillet", "Harbor"]
    wish_list.move(con, first, 1)
    wish_list.move(con, third, 3)
    assert named() == ["Harbor", "Quillet", "Zarrow"]


def test_undo_puts_a_book_back_in_its_old_place(con, wish, named):
    works = [wish(title) for title in ("Harbor", "Quillet", "Zarrow")]
    wish_list.take_off(con, [works[1]])
    assert named() == ["Zarrow", "Harbor"]
    wish_list.put_back(con, works[1], 2)
    assert named() == ["Zarrow", "Quillet", "Harbor"]


@pytest.mark.parametrize("title, author", [(" ", "Ann Doe"), ("the harbor", "Doe, Ann"), ("a" * 301, ""), ("Quillet", "a" * 301)])
def test_an_empty_a_double_and_an_endless_title_are_refused(wish, named, title, author):
    wish("Harbor")
    with pytest.raises(AppError):
        wish(title, author)
    assert named() == ["Harbor"]


def test_a_book_can_be_added_again_after_it_was_taken_off(con, wish, named):
    wish_list.take_off(con, [wish("Harbor")])
    wish("Harbor")
    assert named() == ["Harbor"]


@pytest.mark.parametrize("title, author, there", [
    ("The Harbor", "Ann Doe", True), ("Harbor", "", True), ("Harbor", "Bo Roe", False), ("Quillet", "Ann Doe", False)])
def test_a_wished_book_that_arrived_in_the_library_is_found_but_never_taken_off(con, wish, named, own, title, author, there):
    number, work = wish(title, author), own("Harbor", title_key="harbor")
    assert wish_list.arrived(con) == ({number: work} if there else {})
    assert named() == [title]


def test_a_book_that_left_the_library_again_hasnt_arrived(con, wish, own):
    wish("Harbor")
    own("Harbor", status="missing")
    assert wish_list.arrived(con) == {}


def test_a_wished_place_in_a_series_arrives_also_inside_an_omnibus(con, place, own):
    lantern = names.add_series(con, "Lantern")
    second, fourth = place(lantern, 2), place(lantern, 4)
    omnibus = own("Harbor", series_id=lantern, series_number=1, series_last_number=3)
    assert wish_list.arrived(con) == {second: omnibus} and fourth not in wish_list.arrived(con)


def test_a_book_without_a_title_is_named_by_its_place(con, place, named):
    place(names.add_series(con, "Lantern"), 4)
    assert named() == ["Book 4 of Lantern"]


def test_the_list_stays_after_a_scan_and_when_two_series_become_one(con, wish, place, named):
    wish("Harbor")
    one, other = names.add_series(con, "Lantern"), names.add_series(con, "Lanterns")
    place(other, 2)
    catalog.update_works(con)
    series.merge(con, other, one)
    assert sorted(named()) == ["Book 2 of Lantern", "Harbor"]


def test_the_csv_opens_in_excel_and_runs_nothing(con, tmp_path, wish):
    wish("=HYPERLINK(1)", "Zo\u00eb Doe", True)
    wish("Harbor")
    path = tmp_path / "wish_list.csv"
    assert wish_list.save_csv(con, path) == 2
    assert path.read_bytes().startswith(b"\xef\xbb\xbf") and "'=HYPERLINK(1)" in path.read_text(encoding="utf-8-sig")
    rows = read_csv(path)
    assert [(row["number"], row["title"], row["author"], row["already_read"]) for row in rows] == [
        ("1", "Harbor", "Ann Doe", "no"), ("2", "=HYPERLINK(1)", "Zo\u00eb Doe", "yes")]
