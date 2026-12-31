from datetime import date

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import missing, names, wish_list


@pytest.fixture
def lantern(con):
    return names.add_series(con, "Lantern")


@pytest.fixture
def own(con):
    """Add books of a series, each owned unless another status is given."""
    def own(place, *numbers, status="present", **copy):
        works = []
        for number in numbers:
            work = add_work(con, f"Harbor {number}", series_id=place, series_number=number)
            add_copy(con, work_id=work, path=str(work), status=status, **copy)
            works.append(work)
        return works
    return own


@pytest.fixture
def gaps(con):
    return lambda: {series.name: [gap.number for gap in series.gaps] for series in missing.find(con)}


@pytest.mark.parametrize("owned, expected", [
    ((2, 5), [1, 3, 4]), ((3,), [1, 2]), ((1, 2, 3), []), ((1,), []),
    ((1, 2.5), [2]), ((0.5, 1), []), ((None, 2), [1]), ((None,), []), ((1, 2014), []),
])
def test_only_whole_numbers_before_the_last_owned_book_are_missing(own, lantern, gaps, owned, expected):
    own(lantern, *owned)
    assert gaps() == ({"Lantern": expected} if expected else {})


def test_an_omnibus_covers_all_its_numbers(own, lantern, gaps):
    own(lantern, 1, series="Lantern", series_number=1, series_last_number=3)
    own(lantern, 5)
    assert gaps() == {"Lantern": [4]}


def test_a_book_that_left_the_library_is_missing_and_its_title_is_known(con, own, lantern):
    own(lantern, 1, 3)
    own(lantern, 2, status="missing")
    [series] = missing.find(con)
    assert series.gaps == [missing.Gap(2, "Harbor 2", None)]


@pytest.mark.parametrize("kind, started", [("finished", True), ("started", True), ("didnt_finish", False)])
def test_a_series_is_started_by_reading_a_book_and_not_by_turning_one_down(con, own, lantern, kind, started):
    first, _third = own(lantern, 1, 3)
    add_row(con, "reading_event", work_id=first, kind=kind, source="manual")
    assert [series.started for series in missing.find(con)] == [started]


def test_one_series_can_be_asked_for(con, own, lantern):
    own(lantern, 2)
    own(names.add_series(con, "Zarrow"), 2)
    assert [series.name for series in missing.find(con, lantern)] == ["Lantern"]


def test_a_gap_knows_that_it_is_on_the_wish_list(con, own, lantern):
    own(lantern, 3)
    [number] = wish_list.add_places(con, lantern, [(2, None)], "Ann Doe", date(2001, 2, 3))
    assert [gap.wish for gap in missing.find(con)[0].gaps] == [None, number]
