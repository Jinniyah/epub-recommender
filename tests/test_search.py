"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import json
from datetime import date

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import answers, history, picks, profiles, ranking, wishes
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences
from epub_recommender.search import results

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
    def find(choice=None, preferences=None, llm=None, ask=None, search=None, **wanted):
        settings = Config(Library("x"), (), Libib(), preferences or Preferences(), llm or Llm(), App())
        search = search or wishes.start(con, "a tale", lambda _: Answer(silent | wanted, Usage()), settings.llm, choice).id
        found = results(con, search, settings, ask, TODAY)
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


@pytest.mark.parametrize("source", ["manual", "libib"])
def test_giving_up_on_a_book_doesnt_stop_its_series(con, add, find, source):
    one = add("Lantern One", "Lantern", 1)
    add("Lantern Two", "Lantern", 2)
    if source == "manual":
        add_row(con, "reading_event", work_id=one, kind="started", source=source)
    add_row(con, "reading_event", work_id=one, kind="didnt_finish", source=source)
    assert find()[0] == find("continue")[0] == ["Lantern Two"]


def test_an_unwanted_first_book_leaves_the_rest_of_a_series_never_begun(con, add, find):
    """The rest is worth a try, and it's still a new series to the reader."""
    one = add("Lantern One", "Lantern", 1)
    add("Lantern Two", "Lantern", 2)
    add("Lantern Three", "Lantern", 3)
    add_row(con, "reading_event", work_id=one, kind="didnt_finish", source="manual")
    assert [find(mode)[0] for mode in (None, "new", "continue")] == [["Lantern Two"], ["Lantern Two"], []]


def test_an_unwanted_book_is_passed_over_in_a_series_that_was_begun(con, add, find):
    add("Lantern One", "Lantern", 1, read="2000")
    two = add("Lantern Two", "Lantern", 2)
    add("Lantern Three", "Lantern", 3)
    add_row(con, "reading_event", work_id=two, kind="didnt_finish", source="manual")
    assert find()[0] == ["Lantern Three"]


def test_what_is_wanted_weighs_more_than_having_read_a_series_lately(add, find):
    for name, read, genre in (("Lantern", "2001-02-03", "horror"), ("Zarrow", "", "mystery")):
        add(f"{name} One", name, 1, read=read)
        add(f"{name} Two", name, 2, genre_primary=genre)
    assert find("continue", genres=["mystery"])[0] == ["Zarrow Two", "Lantern Two"]


def test_tastes_count_and_problems_are_passed_on(add, find):
    add("Harbor")
    add("Lantern", tone=["whimsical"])
    titles, found = find(preferences=Preferences(likes=("whimsical", "talking teapots"), loved_books=("Zarrow",)))
    assert titles == ["Lantern", "Harbor"] and len(found.problems) == 2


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


def test_the_search_works_when_the_ai_cant_be_reached(add, find):
    add("Harbor"), add("Lantern")

    def ask(question):
        raise LLMError("No connection.")
    titles, found = find(ask=ask, llm=Llm(rerank=True))
    assert titles == ["Harbor", "Lantern"] and found.version == ranking.VERSION
    assert "didn't reorder" in found.problems[0]


# ---- "Doesn't fit"

SCORES = {scale: {"why": "Made up.", "value": 0} for scale in profiles.SCALES}


@pytest.fixture
def search(con):
    return add_row(con, "search", request="a tale", interpretation=json.dumps(
        {"parser": wishes.VERSION, "mode": None, "wishes": {
            name: [] if field["type"] == "array" else False if field["type"] == "boolean" else wishes.NOT_SAID
            for name, field in wishes.SCHEMA["properties"].items()}}))


@pytest.fixture
def say(con, search):
    def say(work, *codes, **more):
        return answers.give(con, search, work, Llm(), codes, **more)
    return say


def level(scale, value):
    return {"scores": SCORES | {scale: {"why": "Made up.", "value": value}}}


def test_a_reason_lowers_books_at_that_level_or_more_and_never_removes_them(add, find, search, say):
    bloody = add("Bloody", **level("violence", 2))
    add("Bloodier", **level("violence", 3)), add("Mild", **level("violence", 1)), add("Calm")
    assert find(search=search)[0] == ["Bloody", "Bloodier", "Mild", "Calm"]
    say(bloody, "less:violence")
    titles, found = find(search=search)
    assert titles == ["Mild", "Calm", "Bloodier"]
    assert found.picks[2].but == ["too violent"] and found.picks[0].but == []


def test_too_little_lowers_books_that_have_no_more_of_it(add, find, search, say):
    dull = add("Dull", **level("humor_level", 1))
    add("Solemn"), add("Droll", **level("humor_level", 2))
    say(dull, "more:humor_level")
    titles, found = find(search=search)
    assert titles == ["Droll", "Solemn"] and found.picks[1].but == ["not funny enough"]


@pytest.mark.parametrize(("code", "rejected", "alike"), [
    ("less:genre:horror", {"genre_primary": "horror"}, {"genre_secondary": ["horror"]}),
    ("less:tone:bleak", {"tone": ["bleak"]}, {"tone": ["epic", "bleak"]}),
    ("less:humor_style:satirical", {"humor_style": ["satirical"]}, {"humor_style": ["satirical", "dark"]}),
    ("less:content_warnings:war", {"content_warnings": ["war"]}, {"content_warnings": ["gore", "war"]}),
    ("less:length:long", {"length": "long"}, {"length": "doorstopper"}),
    ("less:audience:young adult", {"audience": "young adult"}, {"audience": "young adult"})])
def test_books_that_share_the_trait_move_down(add, find, search, say, code, rejected, alike):
    work = add("Rejected", **rejected)
    add("Alike", **alike), add("Other")
    say(work, code)
    assert find(search=search)[0] == ["Other", "Alike"]


def test_not_this_author_lowers_the_other_books_of_that_author(con, add, find, search, say):
    works = [add(title) for title in ("Harbor", "Lantern", "Quillet")]
    for work, name in zip(works, ("Doe, Ann", "Doe, Ann", "Roe, Bo"), strict=True):
        person = con.execute("SELECT id FROM person WHERE name = ?", (name,)).fetchone()
        add_row(con, "work_author", work_id=work, person_id=person[0] if person else add_row(con, "person", name=name), position=1)
    say(works[0], "less:author:Doe, Ann")
    assert find(search=search)[0] == ["Quillet", "Lantern"]


def test_undo_restores_the_previous_picks(con, add, find, search, say):
    works = [add(title, **level("violence", 2)) for title in ("Harbor", "Lantern")]
    add("Quillet")
    before = find(search=search)[1]
    answer = say(works[0], "less:violence", outcome="read")
    assert find(search=search)[0] == ["Quillet", "Lantern"]
    answers.undo(con, answer.id)
    assert find(search=search)[1] == before
    assert con.execute("SELECT count(*) FROM reading_event").fetchone()[0] == 0


def test_one_undo_leaves_the_other_answers(con, add, find, search, say):
    works = [add(title) for title in ("Harbor", "Lantern", "Quillet")]
    first = say(works[0], outcome="read")
    say(works[1], outcome="read")
    answers.undo(con, first.id)
    assert find(search=search)[0] == ["Harbor", "Quillet"]


def test_not_today_counts_only_in_that_search_and_never_in_all(add, find, search, say):
    say(add("Harbor"), "less:tone:cozy", carry_forward=False)
    say(add("Lantern"), outcome="never")
    add("Quillet")
    assert find(search=search)[0] == ["Quillet"]
    titles, found = find()
    assert titles == ["Harbor", "Quillet"] and found.picks[0].but == []


def test_the_same_reason_about_two_books_counts_once_at_the_widest_level(add, find, search, say):
    works = [add("Harbor", **level("violence", 3)), add("Lantern", **level("violence", 2))]
    add("Quillet", **level("violence", 2))
    for work in works:
        say(work, "less:violence")
    assert find(search=search)[1].picks[0].score == -answers.STRENGTH


def test_a_reason_goes_before_the_ai_order(con, add, find, search, say):
    rejected = add("Rejected", **level("violence", 2))
    add("Calm"), add("Bloody", **level("violence", 2))

    def ask(_question):
        return Answer({"best_first": ["3", "1", "2"]}, Usage(100, 10))
    assert find(search=search, ask=ask, llm=Llm(rerank=True))[0] == ["Bloody", "Rejected", "Calm"]
    say(rejected, "less:violence")
    assert find(search=search, ask=ask, llm=Llm(rerank=True))[0] == ["Calm", "Bloody"]


def test_the_place_of_a_rejected_book_goes_to_the_next_best(con, add, find, search, say):
    works = [add(f"Harbor {number}") for number in range(8)]
    say(works[2])
    assert [pick.work_id for pick in picks.fill(con, find(search=search)[1].picks)] == [*works[:2], *works[3:7]]


def test_the_tbr_list_moves_a_book_up_but_never_past_a_filter(con, add, find):
    add("Harbor")
    works = [add("Quillet"), add("Zarrow", audience="children")]
    for work in works:
        history.change(con, work, "tbr", TODAY)
    assert find(audiences=["adult"])[0] == ["Quillet", "Harbor"]
