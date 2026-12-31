"""Open Library is always a pretend one here."""
import json
from urllib.error import HTTPError

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import descriptions, enrich, profiles
from epub_recommender.common.normalize import author_key
from epub_recommender.common.open_library import record
from epub_recommender.errors import AppError

TEXT = "A lamp maker sails to the empty harbor and finds a letter."


@pytest.fixture
def add(con):
    def add(title, author="Doe, Ann", **copy):
        work = add_work(con, title)
        add_copy(con, work_id=work, path=f"{work}.epub", **copy)
        person = add_row(con, "person", name=author)
        add_row(con, "person_alias", key=author_key(author), person_id=person, name=author)
        add_row(con, "work_author", work_id=work, person_id=person, position=1)
        con.commit()
        return work
    return add


@pytest.fixture
def look_up(con):
    def look_up(*records, ask=None):
        return descriptions.look_up(con, descriptions.pending(con), ask or (lambda title, name: list(records)), lambda *progress: None)
    return look_up


def titles(con):
    return {question.title for question in descriptions.pending(con)}


def details(con):
    [book] = enrich.pending(con)
    return book.details


def test_only_owned_books_without_any_description_are_looked_up(con, add):
    add("Plumwick"), add("Quillet", author="Roe, Bo", blurb="Its own words."), add("Zarrow", author="Poe, Cy", status="missing")
    libib = add("Ottermere", author="Roe, Ben")
    add_row(con, "libib_row", libib_id="1", work_id=libib, data=json.dumps({"description": "Words from Libib."}))
    assert titles(con) == {"Plumwick"}


def test_a_found_description_is_kept_with_its_source_and_goes_to_the_ai(con, add, look_up):
    add("Plumwick")
    assert look_up(record("/works/7", "Plumwick", None, ["Ann Doe"], TEXT)) == 1
    assert tuple(con.execute("SELECT source, source_key, text FROM work_description").fetchone()) == ("Open Library", "/works/7", TEXT)
    assert TEXT in details(con) and titles(con) == set()


def test_a_book_that_isnt_found_is_not_looked_up_again(con, add, look_up):
    add("Plumwick")
    assert look_up() == 0
    assert titles(con) == set() and "description" not in details(con)


def test_a_description_from_a_file_goes_first(con, add, look_up):
    work = add("Plumwick")
    look_up(record("/works/7", "Plumwick", None, ["Ann Doe"], TEXT))
    con.execute("UPDATE copy SET blurb = 'Its own words.' WHERE work_id = ?", (work,))
    assert "Its own words." in details(con) and TEXT not in details(con)


def test_a_profile_from_before_the_description_is_made_again(con, add, look_up, profile):
    work = add("Plumwick")
    add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION, data=json.dumps(profile),
            created_at="1970-01-01T00:00:00Z")
    look_up()
    assert enrich.pending(con) == []  # nothing was found, so nothing changed
    con.execute("DELETE FROM work_description")
    look_up(record("/works/7", "Plumwick", None, ["Ann Doe"], TEXT))
    assert TEXT in details(con)
    add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION, data=json.dumps(profile))
    assert enrich.pending(con) == []


@pytest.mark.parametrize("code", [403, 429])
def test_a_refusal_stops_at_once(con, add, look_up, code):
    add("Plumwick"), add("Quillet", author="Roe, Bo")
    asked = []

    def ask(title, name):
        asked.append(title)
        raise HTTPError("https://example.org", code, "No", None, None)
    with pytest.raises(AppError, match="isn't answering"):
        look_up(ask=ask)
    assert len(asked) == 1 and len(titles(con)) == 2
