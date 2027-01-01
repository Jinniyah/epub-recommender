"""Books read elsewhere, such as from a library (TRK-9). The fixtures are those of the other pages, with a pretend AI."""
# ruff: noqa: F811 (pytest finds a fixture by the name of an argument)
import json
import re

import pytest
from builders import add_copy, add_row
from test_pages import add, app, con, in_progress, reading, trial, undo  # noqa: F401

from epub_recommender import catalog, edits, elsewhere, enrich, export, history, missing, picks, series, wish_list
from epub_recommender.errors import AppError

NO_COPY = "SELECT id FROM work WHERE id NOT IN (SELECT work_id FROM copy)"


FILE = {"title": "Quillet", "title_source": "file", "author": "Doe, Ann", "author_source": "file"}


def in_lantern(number, **names):
    return FILE | {"series": "Lantern", "series_number": number, "series_source": "file"} | names


@pytest.fixture
def borrow(app):
    """Add a book as the panel does, with the box for the AI unticked. Returns the answer."""
    def borrow(title="Quillet", author="Ann Doe", **typed):
        return app.post("/elsewhere", title=title, author=author, **typed)
    return borrow


@pytest.fixture
def work(con):
    return lambda title="Quillet": con.execute("SELECT id FROM work WHERE title = ?", (title,)).fetchone()[0]


@pytest.fixture
def lantern(add, con):
    """Books 1, 3 and 4 of a series are in the library."""
    return {number: add(title, series="Lantern", number=number, copies=[in_lantern(number, title=title)])
            for number, title in ((1, "Harbor"), (3, "Zarrow"), (4, "Plumwick"))}


def words(app, address):
    return " ".join(re.sub(r"<[^>]+>", " ", app.get(address).text).replace("&#39;", "'").split())


def all_rows(con):
    tables = [name for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
              if name != "event_log" and not name.startswith("sqlite_")]
    return {name: sorted(map(str, map(tuple, con.execute(f"SELECT * FROM {name}")))) for name in tables}


def test_it_is_in_my_reading_with_its_date_rating_and_where_it_came_from(app, borrow, con, work):
    done = borrow(date="2/2001", rating="5", came_from="library").json
    assert "is in “My reading”" in done["message"]
    page = words(app, "/my-reading")
    assert "Quillet" in page and "Not in your library. Where it came from: library." in page
    event = history.last_finish(con, work())
    assert (event["date"], event["rating"]) == ("2001-02", 5)


def test_one_in_progress_is_on_home_without_a_folder_to_show(app, borrow):
    borrow(status="reading")
    assert in_progress(app) == ["Quillet"]
    page = app.get("/").text
    assert "Not in your library" in page and "Show in folder" not in page and "physical library" not in page


@pytest.mark.parametrize("typed, problem", [
    ({"title": " "}, "Type the title and the author"), ({"author": ""}, "Type the title and the author"),
    ({"date": "2/30/2001"}, "isn't a date"), ({"date": "2998"}, "hasn't come yet"),
    ({"series": "Lantern", "number": "two"}, "like 3 or 2.5"),
    ({"number": "2"}, "name of the series"), ({"title": "x" * 301}, "too long"), ({"status": "tbr"}, "Choose whether"),
])
def test_with_something_wrong_nothing_is_saved(borrow, con, typed, problem):
    before = all_rows(con)
    answer = borrow(**typed)
    assert answer.status_code == 400 and problem in answer.json["error"]
    assert all_rows(con) == before


def test_its_place_in_a_series_counts_for_progress_and_what_comes_next(app, borrow, con, lantern):
    number = con.execute("SELECT id FROM series").fetchone()[0]
    history.change(con, lantern[1], "read", history.date.today())
    assert picks.next_in_series(con).get(number) == (lantern[3], "Book 2 comes before this, and the app can't find it in your library.")
    borrow(series="Lantern", number="2")
    assert picks.next_in_series(con).get(number) == (lantern[3], "")
    assert "You've read 1 of the 3 you own, and 1 that isn't in your library." in words(app, f"/series/{number}")


def test_a_series_that_began_elsewhere_goes_on_with_the_next_owned_book(app, borrow, con, add):
    owned = add("Zarrow", series="Lantern", number=3, copies=[in_lantern(3, title="Zarrow")])
    number = con.execute("SELECT id FROM series").fetchone()[0]
    for place, title in ((1, "Harbor"), (2, "Quillet")):
        borrow(title, series="Lantern", number=str(place))
    assert picks.next_in_series(con).get(number) == (owned, "")
    assert app.titles(app.search()) == ["Zarrow"]
    assert "You've read 2 that aren't in your library." in words(app, f"/series/{number}")


def test_it_is_never_recommended_listed_or_counted_as_owned(app, borrow, con, add, work, profile):
    add("Harbor")
    borrow(status="reading")
    history.change(con, work(), "unread", history.date.today())  # so only the missing copy keeps it out
    with con:
        add_row(con, "profile", work_id=work(), model="pretend", prompt_version=enrich.profiles.VERSION, data=json.dumps(profile))
    assert app.titles(app.search()) == ["Harbor"]
    assert "You own 1 book and" in words(app, "/authors/1")
    assert "Add to TBR" not in app.get(f"/books/{work()}").text
    with pytest.raises(AppError, match="Only books you own"):
        history.change(con, work(), "tbr", history.date.today())
    assert "Harbor" in app.get("/").text and "Quillet" not in app.get("/").text


def test_a_described_one_doesnt_count_as_the_first_run_of_the_ai(borrow, con, add, work, profile, app):
    add("Harbor", profile_changes=None)
    borrow()
    with con:
        add_row(con, "profile", work_id=work(), model="pretend", prompt_version=enrich.profiles.VERSION, data=json.dumps(profile))
    assert enrich.first_steps(con, enrich.Llm())["books"] == 1


def test_a_book_of_the_library_is_marked_there_after_a_yes(app, borrow, con, add):
    owned = add("Quillet")
    asked = borrow(date="2001", rating="3").json
    assert "You own this book" in asked["ask"] and history.readings(con) == {}
    again = json.loads(re.search(r"data-send='([^']*)'", asked["ask"])[1].replace("&#34;", '"'))
    done = app.post("/elsewhere", **again).json
    assert history.readings(con)[owned].last_read == "2001" and con.execute(NO_COPY).fetchone() is None
    assert "Not in your library" not in words(app, "/my-reading")
    undo(app, done)
    assert history.readings(con) == {}


def test_a_book_that_is_in_the_history_isnt_added_twice(borrow, con):
    borrow()
    answer = borrow("the quillet", "Doe, Ann")
    assert answer.status_code == 400 and "already marked as read" in answer.json["error"]
    assert len(con.execute(NO_COPY).fetchall()) == 1


def test_a_finished_loan_that_was_in_progress_keeps_its_page(app, borrow, con, work):
    borrow(status="reading")
    first = work()
    borrow(rating="5", came_from="a friend")
    assert work() == first and history.readings(con)[first].status == "read"
    assert "Where it came from: a friend." in words(app, f"/books/{first}")


def test_a_later_scan_finds_the_same_book_and_keeps_its_history(app, borrow, con, work, lantern):
    borrow(series="Lantern", number="2", rating="5", came_from="library")
    before = work()
    with con:
        add_copy(con, path="new", work_id=None, **FILE)
    catalog.update_works(con)
    series.place_works(con)
    assert con.execute("SELECT work_id FROM copy WHERE path = 'new'").fetchone()[0] == before
    row = con.execute("SELECT series_number FROM work WHERE id = ?", (before,)).fetchone()
    assert row[0] == 2 and history.readings(con)[before].rating == 5
    page = words(app, f"/books/{before}")
    assert "You read another copy before. Where it came from: library." in page and "Remove this book" not in page


def test_a_scan_keeps_the_series_that_was_typed_and_a_file_wins_over_it(borrow, con, work, lantern):
    borrow(series="Lantern", number="2")
    series.place_works(con)
    assert con.execute("SELECT series_number FROM work WHERE id = ?", (work(),)).fetchone()[0] == 2
    with con:
        add_copy(con, path="new", work_id=work(), **in_lantern(5))
    series.place_works(con)
    assert con.execute("SELECT series_number FROM work WHERE id = ?", (work(),)).fetchone()[0] == 5


@pytest.mark.parametrize("typed", [{}, {"series": "Lantern", "number": "2"}, {"series": "Ottermere", "author": "Bo Roe", "number": "1"},
                                   {"series": "Lantern", "author": "Bo Roe"}, {"status": "reading"}])
def test_undo_leaves_nothing_behind(app, borrow, con, lantern, typed):
    series.place_works(con)
    with con:
        con.execute("DELETE FROM series WHERE id NOT IN (SELECT series_id FROM work)")
    before = all_rows(con)
    undo(app, borrow(**typed).json)
    assert all_rows(con) == before


@pytest.mark.parametrize("typed", [{"rating": "5", "date": "2001"}, {"series": "Ottermere", "author": "Bo Roe", "number": "1"}])
def test_one_added_by_mistake_can_be_removed_and_undo_brings_everything_back(app, borrow, con, work, profile, lantern, typed):
    borrow(**typed)
    with con:
        add_row(con, "profile", work_id=work(), model="pretend", prompt_version=enrich.profiles.VERSION, data=json.dumps(profile))
    app.post(f"/books/{work()}/edit", title="Quillet", authors="Cy Poe", series=typed.get("series", ""), number="", description="A lamp.")
    before, number = all_rows(con), work()
    done = app.post(f"/books/{number}/remove").json
    assert con.execute(NO_COPY).fetchone() is None and not app.get("/my-reading").text.count("Quillet")
    assert app.get(f"/books/{number}").status_code == 404
    assert con.execute("SELECT 1 FROM person WHERE name = 'Poe, Cy'").fetchone() is None
    undo(app, done)
    assert all_rows(con) == before
    assert app.post(done["undo"]["url"]).status_code == 404  # only once


def test_a_removed_book_cant_come_back_twice(app, borrow, con, work):
    borrow()
    done = app.post(f"/books/{work()}/remove").json
    borrow()
    answer = app.post(done["undo"]["url"])
    assert answer.status_code == 400 and "can't be undone" in answer.json["error"]
    assert len(con.execute(NO_COPY).fetchall()) == 1


def test_an_owned_book_cant_be_removed(app, borrow, con, add, work):
    owned = add("Harbor")
    borrow()
    with con:
        add_copy(con, work_id=work(), path="new", status="missing")
    for book in (owned, work()):
        assert app.post(f"/books/{book}/remove").status_code == 400
        assert "Remove this book" not in app.get(f"/books/{book}").text


def test_undo_is_refused_once_the_book_was_changed(app, borrow, con, work):
    done = borrow().json
    history.change(con, work(), "reading", history.date.today())
    assert app.post(done["undo"]["url"]).status_code == 400
    assert work()


def test_undo_of_a_second_time_keeps_where_it_came_from(app, borrow, con, work):
    borrow(came_from="library")
    history.change(con, work(), "unread", history.date.today())
    undo(app, borrow().json)
    assert "Remove this book" in app.get(f"/books/{work()}").text


def test_nothing_is_sent_when_the_box_is_unticked_and_the_page_offers_it_later(app, borrow, con, add, work, profile):
    add("Harbor", profile_changes=None)
    assert "then" not in borrow().json and app.asked == 0
    assert [book.work_id for book in enrich.pending(con)] == [1]  # the run for the whole library leaves it out
    page = app.get(f"/books/{work()}").text
    assert "Let the AI describe it" in page and "not that you read it" in page
    app.described = profile
    done = app.post(f"/books/{work()}/describe").json
    assert "can teach the app" in done["message"] and app.asked == 1
    assert "Let the AI describe it" not in app.get(f"/books/{work()}").text


def test_the_ai_gets_the_book_and_nothing_about_the_reader(app, borrow, con, work, profile, monkeypatch):
    app.described, sent = profile, []
    answer = app.answer
    monkeypatch.setattr(type(app), "answer", lambda _self, *asked: sent.append(asked) or answer(*asked))
    done = borrow(series="Lantern", number="2", date="2001-02-03", rating="1", came_from="a friend", describe=True).json
    assert sent == [] and history.readings(con)[work()].status == "read"  # the book is saved before anything is sent
    [book] = enrich.pending(con, work())
    assert json.loads(book.details.split("\n", 1)[1]) == {"title": "Quillet", "author": "Doe, Ann", "series": "Lantern",
                                                          "number in series": "2"}
    app.post(done["then"]["url"])
    assert enrich.pending(con, work()) == []


def test_the_book_stays_when_the_ai_cant_describe_it(trial, con):
    poor = trial(monthly_budget_usd=0.000001)
    done = poor.post("/elsewhere", title="Quillet", author="Ann Doe", describe=True).json
    answer = poor.post(done["then"]["url"])
    assert answer.status_code == 400 and "limit" in answer.json["error"] and poor.asked == 0
    assert "“Quillet” is in “My reading”. But the AI hasn't described it" in done["then"]["failed"]
    assert "Quillet" in poor.get("/my-reading").text


def test_the_cost_is_kept_if_the_book_was_removed_while_the_ai_was_asked(app, borrow, con, work, profile):
    borrow()
    [book] = enrich.pending(con, work())
    app.post(f"/books/{work()}/remove")
    enrich.run(con, [book], lambda _details: enrich.Answer(profile, enrich.Usage(1000, 1000)), enrich.Llm(), lambda *_done: None)
    assert con.execute("SELECT count(*) FROM profile").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM cost_log").fetchone()[0] == 1


def test_an_empty_place_in_a_series_opens_the_form_filled_in(app, borrow, con, lantern):
    series.place_works(con)
    number = con.execute("SELECT series_id FROM work LIMIT 1").fetchone()[0]
    page = app.get(f"/series/{number}").text
    [address] = re.findall(r'data-open="(/elsewhere[^"]+)"', page)
    form = app.get(address.replace("&amp;", "&")).text
    assert 'name="series" value="Lantern"' in form and 'name="number" value="2"' in form and 'name="author" value="Ann Doe"' in form
    borrow(series="Lantern", number="2", series_id=str(number), author="Bo Roe")  # of another author, but from this page
    page = app.get(f"/series/{number}").text
    assert "/elsewhere" not in page and "Quillet" in page
    assert [gap.title for found in missing.find(con, number) for gap in found.gaps] == ["Quillet"]


def test_a_wish_that_was_read_goes_into_my_reading_and_stays_a_wish(app, borrow, con):
    wish = wish_list.add(con, "Quillet", "Ann Doe", True, history.date.today())
    wish_list.add(con, "Zarrow", "Bo Roe", False, history.date.today())
    page = app.get("/wish-list").text
    assert page.count("/elsewhere?wish=") == 1
    form = app.get(f"/elsewhere?wish={wish}").text
    assert 'name="title" value="Quillet"' in form and 'name="author" value="Ann Doe"' in form
    borrow()
    page = app.get("/wish-list").text
    assert "/elsewhere?wish=" not in page and "See it in your reading" in page and len(wish_list.items(con)) == 2


def test_the_form_escapes_names_and_needs_a_known_place(app, con):
    wish = wish_list.add(con, "<b>Quillet", "Ann Doe", True, history.date.today())
    assert "&lt;b&gt;Quillet" in app.get(f"/elsewhere?wish={wish}").text
    assert app.get("/elsewhere?series=9&number=1").status_code == 404
    assert app.get("/elsewhere?wish=99").status_code == 400
    assert "checked aria-describedby" in app.get("/elsewhere").text


def test_the_export_says_where_it_came_from(borrow, con, tmp_path):
    borrow(date="2001", came_from="library")
    export.save(con, tmp_path / "out")
    text = (tmp_path / "out" / "reading_history.csv").read_text(encoding="utf-8-sig")
    assert "came_from" in text and "Quillet,Ann Doe,read,2001,,,library,manual" in text


def test_two_books_that_turn_out_to_be_one_can_be_taken_apart_again(borrow, con, work, add):
    borrow("Zarrow", came_from="library")
    owned = add("Quillet", copies=[FILE])
    before = con.execute("SELECT * FROM read_elsewhere").fetchall()
    fields = {"authors": "Ann Doe", "series": "", "number": "", "start": "", "description": ""} | dict.fromkeys(edits.SCORES, "0")
    done = edits.save(con, owned, fields | {"title": "Zarrow"}, same=True)
    assert con.execute("SELECT work_id FROM read_elsewhere").fetchall()[0][0] == owned
    edits.take_back(con, done.change)
    assert con.execute("SELECT * FROM read_elsewhere").fetchall() == before


@pytest.mark.parametrize("first, again", [
    ({"came_from": "library"}, {"came_from": "a friend", "series": "Ottermere", "number": "2"}),
    ({"came_from": "library", "series": "Ottermere", "number": "2"}, {"series": "Lantern", "number": "2"}),
    ({"series": "Ottermere"}, {"came_from": "a friend"})])
def test_a_second_time_that_is_refused_or_undone_changes_nothing(app, borrow, con, work, lantern, first, again):
    borrow(status="reading", **first)
    with con:
        con.execute("UPDATE reading_event SET date = '2001-02-03'")
    edits.work_out(con, work())
    before = all_rows(con)
    answer = borrow(date="2001-01", **again)
    assert answer.status_code == 400 and "before that" in answer.json["error"] and all_rows(con) == before
    done = borrow(date="2001-03", **again).json
    assert elsewhere.about(con, work())["came_from"] == again.get("came_from", "")
    undo(app, done)
    with con:  # a new series can stay behind without books. No page shows it
        con.execute("DELETE FROM series WHERE id NOT IN (SELECT series_id FROM work WHERE series_id > 0)")
    assert all_rows(con) == before
