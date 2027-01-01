"""The "Series" page and the page of a universe (SER-1). The fixtures are those of the other pages."""
# ruff: noqa: F811 (pytest finds a fixture by the name of an argument)
import html
import re
from contextlib import closing

import pytest
from builders import add_copy, add_row, add_work
from test_pages import ADDRESS, add, app, con, number_of, trial, universe  # noqa: F401

from epub_recommender import picks, series_pages


@pytest.fixture
def shelf(con, add):
    """Add a series. The keys are numbers, or "?" for an unknown place. The values are "own", "read" (and owned), "gone" (read and
    not owned), "reading", "no" (given up on) or a date it was finished."""
    def shelf(name, author="Doe, Ann", **books):
        for place, state in books.items():
            number = None if place.startswith("unknown") else float(place.strip("_").replace("_", "."))
            work = add(f"{name} {place.strip('_')}", author=author, series=name, number=number, copies=() if state == "gone" else ({},))
            if state != "own":
                kind = {"reading": "started", "no": "didnt_finish"}.get(state, "finished")
                day = state if state[0].isdecimal() else None
                with con:
                    add_row(con, "reading_event", work_id=work, kind=kind, date=day, source="manual")
        with con:
            con.execute("INSERT INTO series_person (series_id, person_id) SELECT DISTINCT series_id, person_id FROM work"
                        " JOIN work_author ON work_id = work.id WHERE series_id = ?", (number_of(con, name),))
        return number_of(con, name)
    return shelf


def words(app, address):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", app.get(address).text)).split())


def names(app, address="/series"):
    return re.findall(r'<h2><a id="series-\d+"[^>]*>([^<]+)</a>', app.get(address).text)


@pytest.mark.parametrize("books, tab, says", [
    ({"_1": "read", "_2": "own"}, "ready", "Next is book 2, Lantern 2."),
    ({"_1": "reading", "_2": "own"}, "ready", "You're reading book 1, Lantern 1."),
    ({"_1": "read", "_2": "no", "_3": "own"}, "ready", "Next is book 3, Lantern 3."),
    ({"_1": "read", "_2": "gone", "_3": "own"}, "ready", "You've read 1 of the 2 you own, and 1 that isn't in your library."),
    ({"_1": "read", "_3": "own"}, "missing", "Book 2 comes before this, and the app can't find it in your library. See book 2"),
    ({"_1": "read", "unknown": "own"}, "missing", "No next book. The app doesn't know the order."),
    ({"_1": "own", "_2": "read"}, "missing", "No unread book that you own has a number that says it comes next."),
    ({"_1": "read", "_2": "no"}, "done", "No book that you own is left to read."),
    ({"_1": "no", "_2": "no"}, "done", "You gave up on 2 of the 2 you own."),
    ({"_1": "gone"}, "done", "You've read 1 that isn't in your library."),
    ({"_1": "own", "_2": "own"}, "new", "Start with book 1, Lantern 1."),
    ({"_1": "no", "_2": "own"}, "new", "Start with book 2, Lantern 2."),
    ({"unknown": "own"}, "new", "No next book. The app doesn't know the order."),
])
def test_each_series_is_in_the_tab_that_says_what_can_be_done(app, shelf, books, tab, says):
    number = shelf("Lantern", **books)
    page = words(app, "/series")  # opens the first tab that has something
    assert f"{series_pages.TABS[tab]} (1)" in page and page.count("(0)") == 3
    assert says in page and "Ann Doe" in page
    assert says.removesuffix(" See book 2") in words(app, f"/series/{number}")  # its own page says the same


def test_an_omnibus_counts_for_all_the_books_in_it(app, add, con, shelf):
    shelf("Lantern", _4="own")
    work = add("All of Lantern", series="Lantern", number=1)
    with con:
        con.execute("UPDATE copy SET series = 'Lantern', series_number = 1, series_last_number = 3 WHERE work_id = ?", (work,))
        add_row(con, "reading_event", work_id=work, kind="finished", source="manual")
    assert "Next is book 4, Lantern 4." in words(app, "/series?tab=ready")


def test_the_link_to_a_missing_book_leads_to_its_wish_list_button(app, shelf):
    number = shelf("Lantern", _2="read", _5="own")  # 1 is missing too, but it isn't what comes next
    [link] = re.findall(r'href="/series/\d+#([^"]+)"', app.get("/series").text)
    assert link == f"wish-{number}-3" and f'id="{link}"' in app.get(f"/series/{number}").text


def test_the_series_read_last_is_on_top_and_says_when(app, shelf):
    shelf("Zarrow", _1="2001-02-03", _2="own")
    shelf("Harbor", _1="1901", _2="own")
    shelf("Quillet", _1="read", _2="own")
    shelf("Ottermere", _1="read", _2="reading")
    assert names(app) == ["Ottermere", "Zarrow", "Harbor", "Quillet"]
    page = words(app, "/series")
    assert "Last read in February 2001." in page and "Last read in 1901." in page and page.count("Last read") == 2
    assert "Last read in February 2001." in words(app, "/series/1")


def test_a_series_is_found_by_its_names_its_author_or_the_series_it_is_part_of(app, shelf, con):
    above = shelf("Lantern", _1="read", _2="own")
    below = shelf("Plumwick", "Roe, Bo", _1="own")
    with con:
        con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (above, below))
        add_row(con, "series_alias", series_id=below, key="fennimore", name="Fennimore")
    assert names(app, "/series?q=bo+ROE") == names(app, "/series?q=fennimore") == ["Plumwick"]  # also picks the right tab
    page = app.get("/series?q=lantern").text
    assert "Next book ready (1)" in page and "Not started (1)" in page
    assert "No series fits." in words(app, "/series?q=zarrow")


def test_a_series_without_any_book_you_own_or_read_isnt_listed(app, add):
    add("Harbor", series="Lantern", number=1, copies=())
    assert names(app) == [] and "No series here." in words(app, "/series")


def test_a_long_list_starts_short_and_keeps_what_was_asked(app, shelf):
    for number in range(32):
        shelf(f"Lantern {number:02}", _1="own")
    page = app.get("/series?tab=new&q=lantern").text
    assert len(names(app, "/series?tab=new&q=lantern")) == 30 and "Showing 30 of 32 series" in page
    assert re.search(r'href="\?tab=new&amp;q=lantern&amp;pages=2#series-\d+"', page)
    assert len(names(app, "/series?tab=new&q=lantern&pages=2")) == 32


def test_every_page_has_the_button_and_a_series_leads_back_to_the_list(app, shelf):
    shelf("Lantern", _1="own")
    assert 'href="/series"' in app.get("/").text
    assert 'href="/series" aria-current="page"' in " ".join(app.get("/series").text.split())
    page = app.client.get("/series/1", headers={"Host": ADDRESS, "Referer": f"http://{ADDRESS}/series?tab=new"}).text
    assert '<a href="/series?tab=new" data-back>Back to your series</a>' in page


def test_a_universe_shows_each_smaller_series_with_its_books_and_progress(app, con, universe):
    above, below = number_of(con, "Lantern"), number_of(con, "Lantern Nights")
    page = app.get(f"/series/{above}").text
    assert f'<h2 id="part-{below}"><a href="/series/{below}">Lantern Nights</a></h2>' in page
    assert f'Contains <a href="/series/{below}">Lantern Nights</a>.' in page
    part = words(app, f"/series/{above}").split("Lantern Nights")[-1]
    assert "You haven't started this series. Start with book 1, Fennimore." in part
    assert f'Part of <a href="/series/{above}">Lantern</a>.' in app.get(f"/series/{below}").text


def test_a_universe_without_books_of_its_own_shows_only_its_parts(app, con, shelf):
    one, two = shelf("Harbor", _1="2001-02-03", _2="own"), shelf("Quillet", _1="own", _3="own")
    with con:
        above = add_row(con, "series", name="Ottermere")
        con.execute("UPDATE series SET parent_id = ? WHERE id IN (?, ?)", (above, one, two))
    page = words(app, f"/series/{above}")
    assert "You've read 1 of the 4 you own." in page and "No next book" not in page and "don't own any" not in page
    page = app.get(f"/series/{above}").text  # the missing book of a part has its own buttons
    assert f'id="wish-{two}-2"' in page and f'id="elsewhere-{two}-2"' in page


def test_a_large_library_asks_the_database_no_more_than_a_small_one(trial, tmp_path):
    from epub_recommender import db

    def asked(number):
        path = tmp_path / f"{number}.db"
        db.migrate(path)
        with closing(db.connect(path)) as con:
            with con:
                for series in range(number):
                    place = add_row(con, "series", name=f"Lantern {series}")
                    for book in (1, 2, 3):
                        work = add_work(con, f"Quillet {series} {book}", series_id=place, series_number=book)
                        add_copy(con, work_id=work, path=f"{work}.epub")
                        if book == 1:
                            add_row(con, "reading_event", work_id=work, kind="finished", source="manual")
            questions = []
            con.set_trace_callback(questions.append)
            found = series_pages.every(con)
            assert len(found) == number and {item["tab"] for item in found} == {"ready"}
            return len(questions)
    assert asked(1500) == asked(2)


def test_the_page_the_searches_and_the_series_agree(app, con, shelf):
    for name in ("Harbor", "Quillet"):
        shelf(name, _1="read", _2="own", _3="own")
    following = {work for work, _note in picks.next_in_series(con).values()}
    titles = {con.execute("SELECT title FROM work WHERE id = ?", (work,)).fetchone()[0] for work in following}
    assert set(app.titles(app.search())) == titles == {"Harbor 2", "Quillet 2"}


def test_a_universe_can_start_with_a_book_of_one_of_its_parts(app, con, shelf):
    above, below = shelf("Harbor", _1="own"), shelf("Quillet", _1="own", _2="own")
    with con:
        con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (above, below))
        con.execute("UPDATE series SET entry_work_id = (SELECT id FROM work WHERE title = 'Quillet 2') WHERE id = ?", (above,))
    for address in (f"/series/{above}", "/series"):
        assert "Start with Quillet 2, from Quillet." in words(app, address)


def test_a_series_known_only_from_a_lost_book_that_was_given_up_on_says_so(app, shelf, con):
    number = shelf("Lantern", _1="no")
    with con:
        con.execute("UPDATE copy SET status = 'missing'")
    assert "You gave up on every book you tried." in words(app, f"/series/{number}")


def test_the_start_of_a_universe_is_next_on_the_pages_of_its_other_series_too(app, con, shelf):
    above, below, other = shelf("Harbor", _1="own"), shelf("Quillet", _1="own"), shelf("Zarrow", _1="own")
    with con:
        con.execute("UPDATE series SET parent_id = ? WHERE id IN (?, ?)", (above, below, other))
        con.execute("UPDATE series SET entry_work_id = (SELECT id FROM work WHERE title = 'Harbor 1') WHERE id = ?", (above,))
    assert app.titles(app.search()) == ["Harbor 1"]
    assert words(app, "/series").count("Start with Harbor 1, from Harbor.") == 2
    for number, times in ((below, 1), (other, 1), (above, 2)):  # the universe shows its two parts
        assert words(app, f"/series/{number}").count("Start with Harbor 1, from Harbor.") == times


def test_every_page_counts_a_loved_book_from_the_settings_as_read(trial, con, shelf):
    number = shelf("Lantern", _1="own", _2="own", _3="own")
    with con:
        con.execute("INSERT INTO work_description (work_id, source, text) SELECT id, 'Open Library', 'A lamp is lost.' FROM work")
    second = con.execute("SELECT id FROM work WHERE title = 'Lantern 2'").fetchone()[0]
    app, strict = trial(loved=("Lantern 1",)), trial()
    assert app.titles(app.search()) == ["Lantern 2"] and strict.titles(strict.search()) == ["Lantern 1"]
    for address in ("/series", f"/series/{number}"):
        assert "book 2, Lantern 2." in words(app, address) and "book 1, Lantern 1." in words(strict, address)
    hint = "It can give away what happens in earlier books."
    assert hint not in app.get(f"/books/{second}").text and hint in strict.get(f"/books/{second}").text
