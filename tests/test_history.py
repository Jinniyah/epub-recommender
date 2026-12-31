import datetime
import sqlite3

import pytest
from builders import add_row, add_work

from epub_recommender.errors import AppError
from epub_recommender.history import CHOICES, Reading, change, choice_of, readings, take_back, undo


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
    """The one exception: a book that was read before stays read when a reread stops."""
    work = add_work(con)
    for kind, day in past:
        add_event(con, work, kind, day)
    before = readings(con).get(work, Reading())
    if choice == choice_of(before):
        with pytest.raises(AppError, match="already marked"):
            change(con, work, choice, LATER)
        return
    number = change(con, work, choice, LATER)
    stopped_reread = before.status == "reading" and before.times_read and choice in ("unread", "didnt_finish")
    assert choice_of(readings(con).get(work, Reading())) == ("read" if stopped_reread else choice)
    take_back(con, number)
    assert readings(con).get(work, Reading()) == before


def test_a_choice_that_isnt_on_the_list_is_refused(con):
    with pytest.raises(AppError):
        change(con, add_work(con), "paused", LATER)
