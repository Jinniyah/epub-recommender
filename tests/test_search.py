"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import json
from datetime import date

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import profiles, ranking, wishes
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences
from epub_recommender.search import results
from epub_recommender.tastes import Adjustment

TODAY = date(2001, 2, 3)


@pytest.fixture
def add(con, profile):
    """Add an owned book with a profile, in a series if a name is given. `read` is the date, or "" if that's unknown."""
    def add(title, series=None, number=None, *, read=None, kind="finished", **changes):
        place = {}
        if series:
            known = con.execute("SELECT id FROM series WHERE name = ?", (series,)).fetchone()
            place = {"series_id": known[0] if known else add_row(con, "series", name=series), "series_number": number}
        work = add_work(con, title, **place)
        add_copy(con, work_id=work, path=f"{work}.epub")
        add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION,
                data=json.dumps(profile | changes))
        if read is not None:
            add_row(con, "reading_event", work_id=work, kind=kind, date=read or None, source="manual")
        return work
    return add


@pytest.fixture
def find(con, silent):
    """Search with these wishes. Returns the titles, best first, and the whole results."""
    def find(choice=None, preferences=None, llm=None, ask=None, reasons=(), **wanted):
        settings = Config(Library("x"), (), Libib(), preferences or Preferences(), llm or Llm(), App())
        search = wishes.start(con, "a tale", lambda _: Answer(silent | wanted, Usage()), settings.llm, choice)
        found = results(con, search.id, settings, ask, reasons, TODAY)
        titles = dict(con.execute("SELECT id, title FROM work").fetchall())
        return [titles[pick.work_id] for pick in found.picks], found
    return find


@pytest.fixture
def shelf(add):
    add("Lantern One", "Lantern", 1, read="2001-02")
    add("Lantern Two", "Lantern", 2)
    add("Zarrow One", "Zarrow", 1)
    add("Zarrow Two", "Zarrow", 2)
    add("Quillet")


def test_continue_shows_only_the_next_book_of_started_series(shelf, find):
    assert find("continue")[0] == ["Lantern Two"]


def test_new_shows_only_what_wasnt_started(shelf, find):
    assert find("new")[0] == ["Zarrow One", "Quillet"]


def test_without_a_mode_both_are_shown(shelf, find):
    assert find()[0] == ["Lantern Two", "Zarrow One", "Quillet"]


def test_the_readers_choice_goes_before_the_request_and_isnt_remembered_with_it(shelf, find):
    assert find("new", mode="continue")[0] == ["Zarrow One", "Quillet"]
    assert find()[0] == ["Lantern Two"]  # the same request again, now by its own words


def test_continue_puts_the_series_read_last_first(add, find):
    for name, read in (("Lantern", ""), ("Zarrow", "1999"), ("Quillet", "2000-11"), ("Plumwick", "2001-02-03")):
        add(f"{name} One", name, 1, read=read)
        add(f"{name} Two", name, 2)
    titles, found = find("continue")
    assert titles == ["Plumwick Two", "Quillet Two", "Zarrow Two", "Lantern Two"]
    assert found.picks[0].why == ["goes on with a series you've been reading"] and found.picks[3].why == []
    assert all(pick.score == 0 for pick in find()[1].picks)  # only when the reader wants to continue


def test_a_series_being_read_now_goes_first(add, find):
    for name, kind, read in (("Lantern", "finished", "2000"), ("Zarrow", "started", "2001-01")):
        add(f"{name} One", name, 1, read=read, kind=kind)
        add(f"{name} Two", name, 2)
    assert find("continue")[0] == ["Zarrow Two", "Lantern Two"]


def test_a_series_stopped_partway_still_goes_on(add, find):
    add("Lantern One", "Lantern", 1, read="2000", kind="didnt_finish")
    add("Lantern Two", "Lantern", 2)
    assert find()[0] == find("continue")[0] == ["Lantern Two"]


def test_what_is_wanted_weighs_more_than_having_read_a_series_lately(add, find):
    for name, read, genre in (("Lantern", "2001-02-03", "horror"), ("Zarrow", "", "mystery")):
        add(f"{name} One", name, 1, read=read)
        add(f"{name} Two", name, 2, genre_primary=genre)
    assert find("continue", genres=["mystery"])[0] == ["Zarrow Two", "Lantern Two"]


def test_tastes_and_reasons_count_and_problems_are_passed_on(add, find):
    add("Harbor")
    add("Lantern", tone=["whimsical"])
    titles, found = find(preferences=Preferences(likes=("whimsical", "talking teapots"), loved_books=("Zarrow",)))
    assert titles == ["Lantern", "Harbor"] and len(found.problems) == 2
    assert find(reasons=[Adjustment("cozy", ("tone:cozy",), "less", standing=False)])[0] == ["Lantern", "Harbor"]


def test_the_ai_order_is_only_used_if_it_is_turned_on(add, find):
    add("Harbor"), add("Lantern")
    asked = []

    def ask(question):
        asked.append(question)
        return Answer({"best_first": ["2"]}, Usage(100, 10))
    titles, found = find(ask=ask)
    assert (titles, found.version, asked) == (["Harbor", "Lantern"], ranking.VERSION, [])
    titles, found = find(ask=ask, llm=Llm(rerank=True))
    assert titles == ["Lantern", "Harbor"] and found.version == f"{ranking.VERSION}+ai1" and len(asked) == 1
    turn_off = Adjustment("whimsical", ("genre:cozy fantasy",), "less")  # both have it, so neither moves up
    assert find(ask=ask, llm=Llm(rerank=True), reasons=[turn_off])[0] == ["Harbor", "Lantern"]


def test_the_search_works_when_the_ai_cant_be_reached(add, find):
    add("Harbor"), add("Lantern")

    def ask(question):
        raise LLMError("No connection.")
    titles, found = find(ask=ask, llm=Llm(rerank=True))
    assert titles == ["Harbor", "Lantern"] and found.version == ranking.VERSION
    assert "didn't reorder" in found.problems[0]
