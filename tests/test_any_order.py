"""Series that can be read in any order (SER-6). The fixtures are those of the other pages."""
# ruff: noqa: F811 (pytest finds a fixture by the name of an argument)
import random
from datetime import date

import pytest
from test_pages import add, app, con, press, trial, undo  # noqa: F401
from test_series_pages import shelf, words  # noqa: F401

from epub_recommender import daily, history, picks, series
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences

SETTINGS = Config(Library("x"), (), Libib(), Preferences(), Llm(), App())


@pytest.fixture
def switch(app):
    """Turn it on or off for a series. Returns the answer."""
    return lambda number, on=True: app.post(f"/series/{number}/any-order", on=on).json


@pytest.fixture
def lantern(shelf):
    """Book 1 isn't owned, and the place of one isn't known."""
    return shelf("Lantern", _2="own", _3="own", unknown="own")


def offered(app, **wanted):
    return set(app.titles(app.search(f"a tale {random.random()}", **wanted)))


def test_any_owned_book_can_come_up_but_one_at_a_time(app, con, lantern, switch):
    assert offered(app) == set()
    done = switch(lantern)
    path = app.search("another tale")
    found = []
    for _ in range(3):
        [title] = app.titles(path)  # one book of the series in each set of picks
        found.append(title)
        [work] = con.execute("SELECT id FROM work WHERE title = ?", (title,)).fetchone()
        app.post(f"{path}/books/{work}/answer")  # not today, so another one takes its place
    assert sorted(found) == ["Lantern 2", "Lantern 3", "Lantern unknown"] and app.titles(path) == []
    undo(app, done)
    assert offered(app) == set()


def test_show_more_fills_the_set_with_the_series_once_nothing_else_is_left(app, add, shelf, switch):
    switch(shelf("Lantern", **{f"_{place}": "own" for place in range(1, 12)}))  # all by one author
    for number in range(8):
        add(f"Quillet {number}", author=f"Doe {number}, Ann")
    path = app.search()

    def shown(number):
        return sum(title.startswith("Lantern") for title in app.titles(f"{path}?pages={number}"))
    assert shown(1) == 1  # the first set is as varied as ever
    assert len(app.titles(path + "?pages=2")) == 12 and shown(2) == 4  # the last 3 others, and 3 to fill it
    assert len(app.titles(path + "?pages=3")) == 18 and len(app.titles(path + "?pages=4")) == 19


def test_nothing_is_said_about_missing_books(app, shelf, switch):
    number = shelf("Lantern", _1="read", _4="own")
    path = app.search()
    assert "2 books come before this" in app.get(path).text
    switch(number)
    assert app.titles(path) == ["Lantern 4"] and "come before this" not in app.get(path).text


def test_a_started_one_goes_on_with_any_book(app, shelf, switch):
    number = shelf("Lantern", _3="read", _1="own", _2="own")
    assert offered(app, mode="continue") == set()
    switch(number)
    assert len(offered(app, mode="continue")) == 1 and offered(app, mode="new") == set()


def test_daily_picks_show_one_book_of_it_in_all_slots_together(con, add, switch):
    for place, genre in enumerate(("cozy fantasy", "space opera", "thriller"), 2):
        add(f"Lantern {place}", series="Lantern", number=place, profile_changes={"genre_primary": genre})

    def shown():
        return [slot.pick.work_id for slot in daily.today(con, SETTINGS, date(2001, 2, 3), random.Random(1)) if slot.pick]
    assert shown() == []
    switch(1)
    assert len(shown()) == 1 and shown() == shown()
    switch(1, on=False)
    assert shown() == []


def test_a_long_series_has_no_better_chance_than_one_book(con, add, switch):
    for place in range(1, 20):
        add(f"Lantern {place}", series="Lantern", number=place)
    alone = add("Quillet")
    switch(1)
    books = [alone, *picks.any_order(con)]
    assert 10 < sum(daily._choose(con, books, random.Random(seed)) == alone for seed in range(40)) < 30


def test_a_book_on_the_tbr_list_can_be_suggested_whatever_its_number(app, con, lantern, switch):
    [third] = con.execute("SELECT id FROM work WHERE title = 'Lantern 3'").fetchone()
    history.change(con, third, "tbr", date.today())
    assert offered(app) == set()
    switch(lantern)
    path = app.search()
    assert app.titles(path) == ["Lantern 3"] and "TBR" in app.get(path).text


def test_it_isnt_on_the_page_with_missing_books_but_keeps_its_wish_list_buttons(app, lantern, switch):
    assert "Lantern" in words(app, "/missing")
    done = switch(lantern)
    assert "No gaps found" in words(app, "/missing") and f'id="wish-{lantern}-1"' in app.get(f"/series/{lantern}").text
    undo(app, done)
    assert "Lantern" in words(app, "/missing")


def test_marking_one_as_read_doesnt_offer_the_earlier_ones(app, con, lantern, switch):
    [third] = con.execute("SELECT id FROM work WHERE title = 'Lantern 3'").fetchone()
    done = app.post(f"/books/{third}/status", status="read").json
    assert "before=" in done["more"]
    undo(app, done)
    switch(lantern)
    assert "before=" not in app.post(f"/books/{third}/status", status="read").json["more"]


def test_a_loved_book_offers_another_one_without_calling_it_the_next(app, con, lantern, switch):
    switch(lantern)
    [third] = con.execute("SELECT id FROM work WHERE title = 'Lantern 3'").fetchone()
    more = app.post(f"/books/{third}/status", status="loved").json["more"]
    assert "Also in this series: <strong>Lantern 2</strong>" in more


def test_the_series_page_has_the_switch_and_names_the_books_to_read(app, lantern, switch):
    address = f"/series/{lantern}"
    assert "These books can be read in any order" in words(app, address) and "No next book." in words(app, address)
    assert 'id="any-order"' in app.get(address).text and " checked>These books" not in app.get(address).text
    assert switch(lantern)["message"] == "The app can suggest any of these books now."
    page = words(app, address)
    assert " checked>These books" in app.get(address).text and "Start with another book" not in page
    assert "Read any of these: “Lantern 2”, “Lantern 3”, “Lantern unknown”." in page
    assert "Not started (1)" in words(app, "/series") and "Read any of these: “Lantern 2”" in words(app, "/series")


def test_only_a_few_titles_are_named_and_the_last_one_is_called_that(app, shelf, switch):
    many = shelf("Lantern", **{f"_{place}": "own" for place in range(1, 9)})
    last = shelf("Quillet", _1="own", _2="read")
    switch(many), switch(last)
    assert "“Lantern 5”, and 3 more." in words(app, f"/series/{many}")
    assert "One is left: “Quillet 1”." in words(app, f"/series/{last}")
    assert "Next book ready (1)" in words(app, "/series")


def test_it_is_in_your_changes_and_can_be_undone_there(app, lantern, switch):
    assert "Series to read in any order" not in app.get("/changes").text
    switch(lantern)
    press(app, app.get("/changes").text.split("Series to read in any order")[1], "Undo")
    assert "Series to read in any order" not in app.get("/changes").text


def test_a_series_that_becomes_part_of_the_same_one_keeps_the_answer(con, shelf, app, switch):
    one, other = shelf("Lantern", _1="own"), shelf("The Lantern", _2="own")
    switch(one)
    with con:
        series.merge(con, one, other)
    assert con.execute("SELECT any_order FROM series WHERE id = ?", (other,)).fetchone()[0] == 1
