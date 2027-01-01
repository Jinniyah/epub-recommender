import datetime
import json

import pytest
from builders import add_copy, add_row, add_work, correct

from epub_recommender import catalog, history, names


@pytest.fixture
def add(con):
    """Add a copy and return its ID."""
    def run(title="Harbor", author="Doe, Ann", **values):
        number = con.execute("SELECT count(*) FROM copy").fetchone()[0]
        return add_copy(con, **{"path": f"{number}.epub", "title": title, "title_source": "filename",
                                "author": author} | values)
    return run


@pytest.fixture
def work_of(con):
    return lambda copy: con.execute("SELECT work_id FROM copy WHERE id = ?", (copy,)).fetchone()[0]


@pytest.fixture
def libib_row(con):
    def run(number="1", title="Harbor", creators="Ann Doe", **data):
        add_row(con, "libib_row", libib_id=number, data=json.dumps(
            {"title": title, "creators": creators, "last_name": creators.split()[-1]} | data))
    return run


def events(con):
    return [tuple(row) for row in con.execute("SELECT work_id, kind, date, rating FROM reading_event ORDER BY id")]


def test_every_form_of_a_story_is_one_work(con, add, work_of):
    copies = [add(), add("The Harbor", "Ann Doe", medium="audiobook"),
              add("Harbor [Dramatized Adaptation]", medium="audiobook", version_kind="dramatized"),
              add(medium="physical", path=None, libib_id="1", title_source="libib"),
              add(status="withdrawn", path=None, libib_id="2")]
    other = add(author="Roe, Bo")
    result = catalog.update_works(con)
    assert len({work_of(copy) for copy in copies}) == 1 and work_of(other) != work_of(copies[0])
    assert (result.works, result.copies, result.added) == (2, 5, 2)


def test_co_authors_can_be_listed_in_any_order(con, add, work_of):
    one, other = add(author="Doe, Ann"), add(author="Roe, Bo; Doe, Ann")
    catalog.update_works(con)
    assert work_of(one) == work_of(other)
    people = [row[0] for row in con.execute("SELECT name FROM work_author JOIN person ON id = person_id ORDER BY position")]
    assert people == ["Doe, Ann", "Roe, Bo"]


def test_copies_without_an_author_are_never_joined(con, add, work_of):
    one, other = add(author=None), add(author=None)
    catalog.update_works(con)
    assert work_of(one) != work_of(other)


def test_different_numbers_in_the_same_series_are_never_joined(con, add, work_of):
    one = add(series="Lantern", series_number=1)
    two = add(series="The Lantern Series", series_number=2)
    unknown = add(series="Lantern")
    result = catalog.update_works(con)
    assert len({work_of(copy) for copy in (one, two, unknown)}) == 3
    assert [[copy["id"] for copy in copies] for copies in result.unsure] == [[one, two, unknown]]


def test_numbers_in_two_different_series_dont_keep_a_book_apart(con, add, work_of):
    one, two = add(series="Lantern", series_number=1), add(series="Lakes", series_number=12)
    unknown = add(series="Lantern")
    assert catalog.update_works(con).unsure == []
    assert work_of(one) == work_of(two) == work_of(unknown)


def test_a_work_keeps_its_id_and_history_when_the_book_is_renamed(con, add, work_of):
    copy = add()
    catalog.update_works(con)
    work = work_of(copy)
    add_row(con, "reading_event", work_id=work, kind="finished", source="manual")
    con.execute("UPDATE copy SET title = 'Harbour', author = 'Doe, Anne'")
    result = catalog.update_works(con)
    assert (work_of(copy), result.added) == (work, 0)
    assert con.execute("SELECT title FROM work").fetchone()[0] == "Harbour"


def test_joined_works_keep_the_id_with_history_and_everything_known_about_both(con, add, work_of):
    add()
    add()
    read = add("Harbour")
    catalog.update_works(con)
    work = work_of(read)
    add_row(con, "reading_event", work_id=work, kind="finished", source="manual")
    add_row(con, "profile", work_id=work_of(1), data="{}", model="m", prompt_version="1")
    con.execute("UPDATE copy SET title = 'Harbor'")
    catalog.update_works(con)
    assert {work_of(copy) for copy in (1, 2, read)} == {work}
    assert con.execute("SELECT work_id FROM profile").fetchone()[0] == work
    assert con.execute("SELECT count(*) FROM work").fetchone()[0] == 1


def test_joining_two_author_names_joins_their_books(con, add, work_of):
    one, other = add(author="Doe, Ann"), add(author="Roe, Ben")
    catalog.update_works(con)
    names.merge_people(con, names.find_person(con, "Roe, Ben"), names.find_person(con, "Doe, Ann"))
    catalog.update_works(con)
    assert work_of(one) == work_of(other)


def test_a_repeated_scan_changes_nothing(con, add, libib_row):
    add()
    add(series="Lantern", series_number=1)
    add(series="Lantern", series_number=2)
    libib_row(status="Completed")
    libib_row("2", "Elsewhere", status="Completed")
    catalog.update_works(con)
    con.commit()
    before = list(con.iterdump())
    assert catalog.update_works(con).added == 0
    assert list(con.iterdump()) == before


def test_the_title_comes_from_the_most_trusted_name(con, add):
    add("The Harbor", title_source="libib", path=None, libib_id="1", medium="physical")
    add("Harbor", title_source="filename")
    catalog.update_works(con)
    assert tuple(con.execute("SELECT title, title_source FROM work").fetchone()) == ("Harbor", "filename")
    correct(con, 1, title="Zarrow")
    catalog.update_works(con)
    assert con.execute("SELECT title FROM work").fetchone()[0] == "Zarrow"


def test_a_cleaned_copy_points_to_the_only_original(con, add):
    original, cleaned = add(), add(version_kind="cleaned")
    catalog.update_works(con)
    link = "SELECT derived_from_copy_id FROM copy WHERE id = ?"
    assert con.execute(link, (cleaned,)).fetchone()[0] == original
    add()
    catalog.update_works(con)
    assert con.execute(link, (cleaned,)).fetchone()[0] is None  # it could be either


def test_an_omnibus_contains_the_works_in_its_range(con, add, work_of):
    inside = [add(f"Part {number}", series="Lantern", series_number=number) for number in (1, 2.5, 3)]
    add("Part 4", series="Lantern", series_number=4)
    add("Part 1 of Another", author="Roe, Bo", series="Lantern", series_number=1)
    omnibus = add("Lantern Omnibus", series="The Lantern", series_number=1, series_last_number=3)
    catalog.update_works(con)
    linked = {tuple(row) for row in con.execute("SELECT * FROM omnibus_work")}
    assert linked == {(omnibus, work_of(copy)) for copy in inside}


def test_libib_statuses_become_history_once(con, add, work_of, libib_row):
    copy = add()
    libib_row("1", status="Completed", completed="2001-02-03", rating="3.5")
    libib_row("2", status="Completed")  # the audiobook of the same story
    catalog.update_works(con)
    assert events(con) == [(work_of(copy), "finished", "2001-02-03", 3.5)]
    history.change(con, work_of(copy), "unread", datetime.date(2001, 3, 4))
    catalog.update_works(con)
    assert events(con) == []  # what was undone in the app doesn't come back


@pytest.mark.parametrize("data,event", [
    ({"status": "Abandoned"}, ("didnt_finish", None, None)),
    ({"status": "In progress", "began": "2001-04-05", "rating": "2.0"}, ("started", "2001-04-05", None)),
    ({"status": "Completed", "completed": "soon", "rating": "9"}, ("finished", None, None)),
    ({"status": "Completed", "rating": "good"}, ("finished", None, None)),
    ({"status": "Not begun"}, None),
    ({}, None),
])
def test_what_each_libib_status_means(con, add, libib_row, data, event):
    add()
    libib_row(**data)
    catalog.update_works(con)
    assert [row[1:] for row in events(con)] == ([event] if event else [])


def test_a_book_read_elsewhere_is_a_work_without_copies_until_its_bought(con, add, work_of, libib_row):
    libib_row(status="Completed")
    libib_row("2", status="Completed")
    assert catalog.update_works(con).works == 0
    [(work, *_)] = events(con)
    names.add_person_alias(con, names.find_person(con, "Doe, Ann"), "Roe, Ben")
    copy = add(author="Roe, Ben")
    catalog.update_works(con)
    assert work_of(copy) == work


def test_a_libib_row_that_fits_two_works_isnt_linked(con, add, libib_row):
    add(series="Lantern", series_number=1)
    add(series="Lantern", series_number=2)
    libib_row()
    catalog.update_works(con)
    assert con.execute("SELECT work_id FROM libib_row").fetchone()[0] is None


def test_the_tbr_list_stays_after_a_scan_also_when_two_works_become_one(con, add, work_of):
    kept, first, second = add(), add("Quillet"), add("Quilet")
    catalog.update_works(con)
    for copy in (kept, second):
        history.change(con, work_of(copy), "tbr", datetime.date(2001, 3, 4))
    catalog.update_works(con)
    assert history.tbr(con) == [work_of(second), work_of(kept)]
    catalog.merge_works(con, work_of(second), work_of(first))
    assert history.tbr(con) == [work_of(first), work_of(kept)]


@pytest.fixture
def two(con):
    """Two books that turn out to be one: the one that goes, and the one that stays."""
    return add_work(con, "Quillet"), add_work(con, "Quiet Lake")


@pytest.mark.parametrize("gone, stays, kept", [("A lamp.", None, "A lamp."), (None, "A lake.", "A lake."),
                                               ("A lamp.", "A lake.", "A lake.")])
def test_joining_keeps_a_real_description_over_nothing_found(con, two, gone, stays, kept):
    for work, text in zip(two, (gone, stays), strict=True):
        add_row(con, "work_description", work_id=work, source="Open Library", text=text)
    catalog.merge_works(con, *two)
    assert [tuple(row) for row in con.execute("SELECT work_id, text FROM work_description")] == [(two[1], kept)]


@pytest.mark.parametrize("gone, stays, kept", [(1, None, 1), (0, None, 0), (None, 1, 1), (1, 0, 0)])
def test_joining_keeps_an_answer_about_a_number(con, two, gone, stays, kept):
    for work, accepted in zip(two, (gone, stays), strict=True):
        add_row(con, "number_suggestion", work_id=work, service="Wikidata", number=3, accepted=accepted)
    catalog.merge_works(con, *two)
    assert [tuple(row) for row in con.execute("SELECT work_id, accepted FROM number_suggestion")] == [(two[1], kept)]


def test_joining_keeps_the_answer_that_a_third_book_is_another_one(con, two):
    third = add_work(con, "Zarrow")
    add_row(con, "different_book", one_id=two[0], other_id=third)
    catalog.merge_works(con, *two)
    assert [tuple(row) for row in con.execute("SELECT * FROM different_book")] == [(two[1], third)]
