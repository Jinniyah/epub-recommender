"""No AI anywhere: today's picks cost nothing."""
import json
import random
from dataclasses import replace
from datetime import date, timedelta

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import daily, history, profiles
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences
from epub_recommender.errors import AppError

DAY = date(2001, 2, 3)
SETTINGS = Config(Library("x"), (), Libib(), Preferences(), Llm(), App())
FANTASY = "fantasy"


@pytest.fixture
def add(con, profile):
    def add(title, genre="cozy fantasy", *, owned=True, series=None, number=None, **changes):
        work = add_work(con, title, series_id=series, series_number=number)
        add_copy(con, work_id=work, path=str(work), status="present" if owned else "missing")
        add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION,
                data=json.dumps(profile | {"genre_primary": genre} | changes))
        return work
    return add


@pytest.fixture
def picked(con):
    """Today's pick in each slot, always with the same dice."""
    dice = random.Random(1)

    def picked(day=DAY, settings=SETTINGS):
        return {slot.name: slot.pick and slot.pick.work_id for slot in daily.today(con, settings, day, dice)}
    picked.other = lambda *names, day=DAY: daily.another(con, SETTINGS, names or SETTINGS.app.daily_picks, day, dice)
    return picked


def test_there_is_one_pick_of_each_kind_by_its_main_genre(add, picked):
    works = [add("Harbor", "space opera"), add("Quillet", "urban fantasy", genre_secondary=["mystery"]), add("Zarrow", "thriller")]
    add("Plumwick", "romance")
    assert list(picked().values()) == works


def test_only_books_that_a_search_could_show_are_picked(con, add, picked):
    add("Missing", owned=False)
    add("For children", audience="children")
    history.change(con, add("Read"), "read", DAY)
    history.change(con, add("Turned down"), "didnt_finish", DAY)
    series = add_row(con, "series", name="Lantern")
    add("Lantern Two", series=series, number=2)
    assert picked()[FANTASY] is None


def test_the_picks_stay_the_same_all_day_and_change_the_next(add, picked):
    for title in ("Harbor", "Quillet", "Zarrow"):
        add(title)
    first = picked()
    assert all(picked() == first for _ in range(5))
    assert picked(DAY + timedelta(1)) != first


def test_no_book_comes_back_before_every_other_had_its_turn(add, picked):
    works = {add(title) for title in ("Harbor", "Quillet", "Zarrow", "Plumwick")}
    seen = [picked()[FANTASY]]
    for number in range(1, 4):
        if number % 2:
            picked.other(FANTASY)
            seen.append(picked()[FANTASY])
        else:
            seen.append(picked(DAY + timedelta(number))[FANTASY])
    assert set(seen) == works


def test_another_changes_only_that_slot_and_can_be_undone(con, add, picked):
    for title in ("Harbor", "Quillet"):
        add(title)
        add(f"{title} in space", "space opera")
    before = picked()
    number = picked.other(FANTASY)
    after = picked()
    assert after[FANTASY] != before[FANTASY] and after | {FANTASY: before[FANTASY]} == before
    daily.back(con, number, DAY)
    assert picked() == before


def test_three_others_can_be_undone_together(con, add, picked):
    for genre in ("space opera", "cozy fantasy", "crime"):
        for title in ("Harbor", "Quillet"):
            add(title, genre)
    before = picked()
    number = picked.other()
    assert not set(picked().values()) & set(before.values())
    daily.back(con, number, DAY)
    assert picked() == before


def test_there_is_no_other_book_when_there_is_only_one(add, picked):
    add("Harbor")
    with pytest.raises(AppError, match="no other book"):
        picked.other(FANTASY)


def test_a_pick_that_was_read_makes_way_and_comes_back_with_undo(con, add, picked):
    for title in ("Harbor", "Quillet", "Zarrow"):
        add(title)
    first = picked()[FANTASY]
    number = history.change(con, first, "read", DAY)
    second = picked()[FANTASY]
    assert second != first and picked()[FANTASY] == second
    history.take_back(con, number)
    assert picked()[FANTASY] == first


def test_books_on_the_tbr_list_come_up_more_often(con, add):
    works = [add(f"Harbor {number}") for number in range(20)]
    history.change(con, works[7], "tbr", DAY)
    dice, books = random.Random(2), dict.fromkeys(works)
    times = sum(daily._choose(con, books, dice) == works[7] for _ in range(300))
    assert 80 < times < 140  # about a third, and not one in twenty


def test_the_kinds_are_a_setting(add, picked):
    add("Harbor", "horror")
    assert picked(settings=replace(SETTINGS, app=App(daily_picks=("horror", "nonsense")))) == {"horror": 1, "nonsense": None}
    assert daily.genres("mystery or suspense") == {"mystery", "cozy mystery", "thriller", "crime"}
