import sqlite3

import pytest
from builders import add_work

from epub_recommender import names
from epub_recommender.common.matcher import identify
from epub_recommender.errors import AppError


def test_spellings_and_pen_names_lead_to_one_person(con):
    ana = names.add_person(con, "Doe, Ana B.")
    names.add_person_alias(con, ana, "Roe, Ben")
    assert names.add_person(con, "Ana B Doe") == names.find_person(con, "Ben Roe") == ana
    assert names.find_person(con, "Poe, Cy") is None


def test_books_under_a_pen_name_match_the_preferred_name(con):
    ana = names.add_person(con, "Doe, Ana")
    names.add_person_alias(con, ana, "Roe, Ben")
    aliases = names.author_aliases(con)
    assert identify("Roe, Ben", "Quiet", aliases=aliases) == identify("Doe, Ana", "Quiet", aliases=aliases)


def test_a_name_cannot_belong_to_two_people(con):
    names.add_person(con, "Doe, Ana")
    ben = names.add_person(con, "Roe, Ben")
    with pytest.raises(AppError, match="another author"):
        names.add_person_alias(con, ben, "Doe, Ana")
    names.add_person_alias(con, ben, "Roe, Ben")  # already theirs: nothing to do


def test_two_authors_can_each_have_a_series_with_the_same_name(con):
    one, other = names.add_series(con, "The River"), names.add_series(con, "River Trilogy")
    names.add_series_alias(con, one, "Riverlands")
    names.add_series_alias(con, one, "The River Series")  # same key as before: nothing to do
    assert names.find_series(con, "River") == [one, other]
    assert names.find_series(con, "Riverlands") == [one]


def test_a_series_can_never_be_inside_itself(con):
    universe, series, part = (names.add_series(con, name) for name in ("Lakes", "River", "Stream"))
    con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (universe, series))
    con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (series, part))
    for parent in (universe, series, part):
        with pytest.raises(sqlite3.IntegrityError, match="inside itself"):
            con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (parent, universe))


def test_a_work_can_have_an_unknown_position_but_not_a_position_in_no_series(con):
    river = names.add_series(con, "River")
    work = add_work(con, series_id=river)
    assert con.execute("SELECT series_number FROM work WHERE id = ?", (work,)).fetchone()[0] is None
    with pytest.raises(sqlite3.IntegrityError):
        add_work(con, "Loud", series_number=1)


def test_deleting_the_starting_book_only_clears_the_override(con):
    river, work = names.add_series(con, "River"), add_work(con)
    con.execute("UPDATE series SET entry_work_id = ?", (work,))
    con.execute("DELETE FROM work WHERE id = ?", (work,))
    assert tuple(con.execute("SELECT id, entry_work_id FROM series").fetchone()) == (river, None)
