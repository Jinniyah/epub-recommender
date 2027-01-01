"""The "My reading" page. The fixtures are those of the other pages."""
# ruff: noqa: F811 (pytest finds a fixture by the name of an argument)
import re
from datetime import date

import pytest
from builders import add_row
from test_pages import ADDRESS, add, app, con, reading, trial, undo  # noqa: F401

from epub_recommender import history

YEAR = str(date.today().year)


@pytest.fixture
def read(con, add):
    """Add a book that was finished on these days, None for an unknown one."""
    def read(title, *days, rating=None, kind="finished", **book):
        work = add(title, **book)
        with con:
            for day in days:
                add_row(con, "reading_event", work_id=work, kind=kind, date=day, rating=rating, source="manual")
        return work
    return read


def shown(app, address="/my-reading"):
    """The titles in the list, in order."""
    return re.findall(r'<h2><a id="book-\d+"[^>]*>([^<]+)</a>', app.get(address).text)


def words(app, address="/my-reading"):
    return " ".join(re.sub(r"<[^>]+>", " ", app.get(address).text).split())


def test_a_reread_counts_for_its_year_but_once_in_all_and_unknown_dates_only_in_all(app, read):
    read("Harbor", "2001-02-03", f"{YEAR}-01-01")
    read("Quillet", YEAR)
    read("Zarrow", None)
    read("Lantern", "2001", None)  # one of its dates is known
    page = words(app)
    assert "You've read 2 books this year, and 4 in all. One of them has no date" in page
    assert "Read (4)" in page and "Life is too short (0)" in page
    assert "Read 2 times, also finished 2001-02-03" in page


def test_nothing_read_yet_says_how_to_start(app):
    assert "You haven't marked a book as read yet" in words(app) and "Nothing here" in words(app, "/my-reading?tab=didnt_finish")


@pytest.mark.parametrize("sort, expected", [
    ("newest", ["Zarrow", "Harbor", "The Quillet", "Brindlecote"]), ("", ["Zarrow", "Harbor", "The Quillet", "Brindlecote"]),
    ("title", ["Brindlecote", "Harbor", "The Quillet", "Zarrow"]), ("author", ["Zarrow", "Brindlecote", "Harbor", "The Quillet"]),
    ("rating", ["The Quillet", "Zarrow", "Harbor", "Brindlecote"]),
])
def test_the_list_can_be_sorted_and_unknown_dates_and_ratings_come_last(app, read, sort, expected):
    read("The Quillet", "1901", rating=5, author="Roe, Bo")
    read("Harbor", "1901-08-01", author="Poe, Cy")
    read("Brindlecote", None, author="Doe, Ann")
    read("Zarrow", "1901-09", rating=3, author="Coe, Di")
    assert shown(app, f"/my-reading?sort={sort}") == expected


@pytest.mark.parametrize("asked, expected", [
    ("when=2001", ["Harbor"]), ("when=2002", ["Quillet", "Harbor"]), ("when=none", ["Zarrow"]),
    ("when=1066", ["Quillet", "Harbor", "Zarrow"]),
    ("unrated=1", ["Harbor", "Zarrow"]), ("q=harb", ["Harbor"]), ("q=bo+ROE", ["Quillet"]), ("q=harbor&when=none", []),
    ("unrated=1&when=2002", ["Harbor"]),
])
def test_the_list_can_be_filtered(app, read, asked, expected):
    read("Harbor", "2001-02-03", "2002")
    read("Quillet", "2002-11", rating=3, author="Roe, Bo")
    read("Zarrow", None)
    assert shown(app, f"/my-reading?{asked}") == expected


def test_books_given_up_on_have_their_own_tab(app, read, add):
    read("Harbor", "2001-02-03", kind="didnt_finish")
    read("Quillet", "2001-02-03")
    reread = read("Zarrow", "2001-02-03")
    app.post(f"/books/{reread}/status", status="reading")
    app.post(f"/books/{add('Plumwick')}/status", status="reading")
    assert shown(app, "/my-reading?tab=didnt_finish") == ["Harbor"] and "2001-02-03" in words(app, "/my-reading?tab=didnt_finish")
    assert shown(app) == ["Zarrow", "Quillet"]  # a reread was read before, a book that is read for the first time wasn't


def test_show_more_keeps_the_tab_the_sort_and_the_filters(app, read):
    for number in range(21):
        read(f"Harbor {number:02}", "2001")
    address = "/my-reading?sort=title&when=2001&q=harbor&unrated=1"
    page = app.get(address).text
    assert len(shown(app, address)) == 20 and "Showing 20 of 21 books" in words(app, address)
    more = re.search(r'data-more href="([^"]+)"', page)[1].replace("&amp;", "&")
    for part in ("tab=read", "sort=title", "when=2001", "q=harbor", "unrated=1", "pages=2"):
        assert part in more
    assert len(shown(app, "/my-reading" + more.split("#")[0])) == 21


@pytest.mark.parametrize("day", ["2001-02-03", "2001-02", "2001", " 2001 ", ""])
def test_a_date_can_be_corrected_to_a_day_a_month_a_year_or_unknown(app, read, con, day):
    work = read("Harbor", "2002-03-04")
    event = history.last_finish(con, work)["id"]
    done = app.post(f"/readings/{event}/date", date=day, here=True).json
    assert done["message"] == "The date of “Harbor” is saved." and reading(con, work).last_read == (day.strip() or None)
    undo(app, done)
    assert reading(con, work).last_read == "2002-03-04"


@pytest.mark.parametrize("typed, saved", [("2/13/2001", "2001-02-13"), ("02/03/2001", "2001-02-03"), ("2/2001", "2001-02"),
                                          (" 12/2001 ", "2001-12")])
def test_a_date_can_be_typed_with_the_month_first(app, read, con, typed, saved):
    work = read("Harbor", None)
    app.post(f"/readings/{history.last_finish(con, work)['id']}/date", date=typed, here=True)
    assert reading(con, work).last_read == saved
    assert f'value="{saved}"' in app.get("/my-reading").text


@pytest.mark.parametrize("day", [str(date.today().year + 1), f"{date.today().year + 1}-01", "2001-13", "0000", "200", "2001-2", "20010203",
                                 "2001-02-", "٢٠٠١",
                                 "2/3/01", "13/2/2001", "2/30/2001", "13/2001", "0/2001", "2/3/", "/2001", "1/2/3/2001",
                                 f"1/{date.today().year + 1}"])
def test_a_month_or_year_that_cant_be_is_refused(app, read, con, day):
    work = read("Harbor", "2002-03-04")
    assert app.post(f"/readings/{history.last_finish(con, work)['id']}/date", date=day, here=True).status_code == 400
    assert reading(con, work).last_read == "2002-03-04"


@pytest.mark.parametrize("day, fits", [("2001-05", True), ("2001", True), ("2001-04", False), ("2000", False), ("2001-05-09", False)])
def test_a_month_or_year_before_the_start_is_refused(con, add, day, fits):
    work = add("Harbor")
    history.change(con, work, "reading", date(2001, 5, 10))
    history.change(con, work, "read", date(2001, 6, 1))
    event = history.last_finish(con, work)["id"]
    if not fits:
        with pytest.raises(history.AppError, match="You started it on 2001-05-10"):
            history.set_date(con, event, day, date.today())
    else:
        history.set_date(con, event, day, date.today())
    assert reading(con, work).status == "read"


def test_the_rating_counts_right_away_and_has_undo(app, read, con):
    work = read("Harbor", "2001")
    done = app.post(f"/readings/{history.last_finish(con, work)['id']}/rating", rating=3, here=True).json
    assert done["message"] == "How you liked “Harbor” is saved." and not shown(app, "/my-reading?unrated=1")
    undo(app, done)
    assert shown(app, "/my-reading?unrated=1") == ["Harbor"]


def test_back_to_not_read_leaves_the_list_and_undo_brings_all_of_it_back(app, read, con):
    work = read("Harbor", "2001", "2002-05", rating=3)
    before = reading(con, work)
    done = app.post(f"/books/{work}/status", status="unread", here=True).json
    assert shown(app) == []
    undo(app, done)
    assert shown(app) == ["Harbor"] and reading(con, work) == before


def test_what_is_typed_in_the_address_is_shown_as_text(app, read):
    read("Harbor", "2001")
    page = app.get("/my-reading?q=<script>&tab=<b>&sort=<b>&when=<b>").text
    assert "<script>" not in page.replace("<script src", "") and "<b>" not in page


def test_pages_opened_from_the_list_lead_back_to_the_same_list(app, read):
    work = read("Harbor", "2001")
    came = {"Host": ADDRESS, "Referer": f"http://{ADDRESS}/my-reading?sort=title"}
    assert '<a href="/my-reading?sort=title" data-back>Back to your reading</a>' in app.client.get(f"/books/{work}", headers=came).text
