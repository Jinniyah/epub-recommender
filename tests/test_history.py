import datetime
import sqlite3

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender.errors import AppError
from epub_recommender.history import CHOICES, Reading, change, choice_of, rate, readings, take_back, tbr, undo


def add_event(con, work, kind, date=None, **values):
    return add_row(con, "reading_event", work_id=work, kind=kind, date=date, **{"source": "manual"} | values)


@pytest.mark.parametrize(("events", "expected"), [
    ([("started", None)], Reading("reading")),
    ([("started", None), ("finished", None)], Reading("read", 1)),
    ([("finished", None)], Reading("read", 1)),
    ([("started", "2024"), ("didnt_finish", "2024")], Reading("didnt_finish")),
    # Rereads
    ([("finished", "2019"), ("finished", "2024-05")], Reading("read", 2, "2024-05")),
    ([("finished", None), ("started", "2024-05-01")], Reading("reading", 1)),
    ([("finished", "2019"), ("started", "2024"), ("didnt_finish", "2024")], Reading("read", 1, "2019")),
    ([("didnt_finish", "2019"), ("finished", "2024")], Reading("read", 1, "2024")),
    # Recorded out of order: an old finish doesn't end today's reading
    ([("started", "2024-05-01"), ("finished", "2019")], Reading("reading", 1, "2019")),
    ([("finished", "2024-05-20"), ("started", "2024-05-01")], Reading("read", 1, "2024-05-20")),
    # Same day or only the year known: the order they were recorded in decides
    ([("started", "2024-05-01"), ("finished", "2024-05-01")], Reading("read", 1, "2024-05-01")),
    ([("finished", "2024"), ("started", "2024-05-01")], Reading("reading", 1, "2024")),
])
def test_status_is_derived_from_the_events(con, events, expected):
    work = add_work(con)
    for kind, date in events:
        add_event(con, work, kind, date)
    assert readings(con) == {work: expected}


def test_a_book_without_events_is_unread(con):
    assert readings(con).get(add_work(con), Reading()).status == "unread"


def test_the_newest_rating_counts(con):
    work = add_work(con)
    add_event(con, work, "finished", "2024", rating=4.5)
    add_event(con, work, "finished", "2019", rating=3)
    add_event(con, work, "finished", "2020")
    assert readings(con)[work].rating == 3


def test_undo_puts_the_status_back(con):
    work = add_work(con)
    add_event(con, work, "started")
    done = add_event(con, work, "finished")
    assert undo(con, done) == 1
    assert readings(con)[work].status == "reading"


def test_undo_removes_a_whole_bulk_action_and_nothing_else(con):
    first, second, other = (add_work(con, title) for title in ("Quiet", "Loud", "Still"))
    add_event(con, first, "finished", batch_id="b1")
    last = add_event(con, second, "finished", batch_id="b1")
    add_event(con, other, "finished", batch_id="b2")
    add_event(con, other, "finished")
    assert undo(con, last) == 2
    assert list(readings(con)) == [other]


@pytest.mark.parametrize("date", ["2019", "2019-05", "2020-02-29", None])
def test_partial_and_unknown_dates_are_kept_as_given(con, date):
    add_event(con, add_work(con), "finished", date)
    assert con.execute("SELECT date FROM reading_event").fetchone()[0] == date


@pytest.mark.parametrize("values", [
    {"date": ""}, {"date": "19"}, {"date": "2019-13"}, {"date": "2019-02-30"}, {"date": "2019-5-1"},
    {"date": "05/20/2019"}, {"date": " 2019-05-2"}, {"date": "2019-05-20T10:00"},
    {"rating": 0}, {"rating": 5.5}, {"rating": 4.2},
    {"kind": "started", "rating": 5}, {"kind": "paused"}, {"work_id": 99}, {"source": "guess"},
])
def test_events_that_make_no_sense_are_refused(con, values):
    with pytest.raises(sqlite3.IntegrityError):
        add_row(con, "reading_event", **{"work_id": add_work(con), "kind": "finished", "source": "manual"} | values)


def test_a_work_with_history_cannot_be_deleted(con):
    work = add_work(con)
    add_event(con, work, "finished")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("DELETE FROM work")


LATER = datetime.date(2001, 3, 4)
PASTS = [[], [("started", "2001-02-02")], [("finished", "2001")], [("finished", "2001"), ("started", "2001-02-02")],
         [("didnt_finish", None)], [("started", None), ("finished", "2001-02-03")]]


@pytest.mark.parametrize("choice", CHOICES)
@pytest.mark.parametrize("past", PASTS)
def test_a_choice_becomes_the_status_and_undo_restores_the_whole_past(con, past, choice):
    """A book that was read before stays read when a reread stops, and can't go on the TBR list."""
    work = add_work(con)
    add_copy(con, work_id=work, path="1")
    for kind, day in past:
        add_event(con, work, kind, day)
    before = readings(con).get(work, Reading())
    if choice == choice_of(before):
        with pytest.raises(AppError, match="already marked"):
            change(con, work, choice, LATER)
        return
    if choice == "tbr" and before.times_read:
        with pytest.raises(AppError, match="read that book before"):
            change(con, work, choice, LATER)
        return
    number = change(con, work, choice, LATER)
    stopped_reread = before.status == "reading" and before.times_read and choice in ("unread", "didnt_finish")
    assert choice_of(readings(con).get(work, Reading()), work in tbr(con)) == ("read" if stopped_reread else choice)
    take_back(con, number)
    assert readings(con).get(work, Reading()) == before and tbr(con) == []


@pytest.fixture
def three(con):
    """Three owned books on the TBR list. The one added last is on top."""
    works = [add_work(con, title) for title in ("Harbor", "Quillet", "Zarrow")]
    for work in works:
        add_copy(con, work_id=work, path=str(work))
        change(con, work, "tbr", LATER)
    assert tbr(con) == works[::-1]
    return works


@pytest.mark.parametrize("choice", ["unread", "reading", "read", "loved", "didnt_finish"])
def test_a_book_leaves_the_tbr_list_by_itself_and_undo_puts_it_back_in_its_place(con, three, choice):
    number = change(con, three[1], choice, LATER)
    assert tbr(con) == [three[2], three[0]]
    take_back(con, number)
    assert tbr(con) == [three[2], three[1], three[0]]


def test_one_undo_for_read_it_and_its_rating_puts_the_book_back_on_the_list(con, three):
    number = rate(con, 1, 3, since=change(con, three[1], "read", LATER))
    take_back(con, number)
    assert tbr(con) == [three[2], three[1], three[0]]


def test_a_book_marked_not_read_after_reading_isnt_on_the_list_again(con, three):
    for choice in ("read", "unread"):
        change(con, three[1], choice, LATER)
    assert tbr(con) == [three[2], three[0]]


def test_an_old_undo_is_refused_when_the_book_left_the_list_since(con, three):
    [number] = con.execute("SELECT max(id) FROM event_log").fetchone()
    change(con, three[2], "unread", LATER)
    with pytest.raises(AppError, match="changed again"):
        take_back(con, number)


def test_only_an_owned_book_can_be_on_the_tbr_list(con):
    work = add_work(con)
    add_copy(con, work_id=work, path="1", status="missing")
    with pytest.raises(AppError, match="Only books you own"):
        change(con, work, "tbr", LATER)


def test_a_choice_that_isnt_on_the_list_is_refused(con):
    with pytest.raises(AppError):
        change(con, add_work(con), "paused", LATER)
