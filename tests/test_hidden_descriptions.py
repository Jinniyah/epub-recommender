"""Descriptions of later books, which can give away the story (SER-5). The fixtures are those of the other pages."""
# ruff: noqa: F811 (pytest finds a fixture by the name of an argument)
import pytest
from builders import correct
from test_pages import add, app, con, trial  # noqa: F401
from test_series_pages import shelf  # noqa: F401

from epub_recommender import picks

BUTTON = "<summary>Show description. It can give away what happens in earlier books.</summary>"


@pytest.fixture
def hidden(con):
    """Whether the text of this book is hidden on its page."""
    return lambda title: picks.gives_away(con, con.execute("SELECT id FROM work WHERE title = ?", (title,)).fetchone()[0])


@pytest.mark.parametrize("books, work, expected", [
    ({"_1": "own", "_2": "own"}, "1", False),
    ({"_1": "own", "_2": "own"}, "2", True),
    ({"_0_5": "own", "_1": "own"}, "1", False),  # a prequel gives nothing away about the first book
    ({"_1": "read", "_2": "own", "_3": "own"}, "2", False),
    ({"_1": "read", "_2": "own", "_3": "own"}, "3", True),
    ({"_1": "read", "_2": "no", "_3": "own"}, "3", False),  # giving up on a book is being done with it
    ({"_1": "read", "_2": "gone", "_3": "own", "_4": "own"}, "3", False),
    ({"_1": "read", "_3": "own"}, "3", True),  # the next one, but book 2 is missing
    ({"_2": "own"}, "2", True),  # book 1 isn't in the library at all
    ({"_1": "own", "_2": "own", "_3": "read"}, "3", False),  # it was read, so it can't give anything away
    ({"_1": "own", "_2": "reading"}, "2", False),
    ({"_1": "read", "_2": "read", "_2_5": "own", "_3": "read"}, "2.5", False),
    ({"_1": "own", "unknown": "own"}, "unknown", True),
    ({"_1": "read", "unknown": "own"}, "unknown", False),
    ({"unknown": "own"}, "unknown", False),
    ({"_1901": "own"}, "1901", False),  # a year or an issue, not the place of a book
])
def test_a_later_book_is_hidden_until_the_ones_before_it_are_read(shelf, hidden, books, work, expected):
    shelf("Lantern", **books)
    assert hidden(f"Lantern {work.replace('.', '_')}") is expected


def test_an_omnibus_that_was_read_counts_for_all_its_books(add, con, app, shelf, hidden):
    shelf("Lantern", _4="own", _5="own")
    work = add("All of Lantern", series="Lantern", number=1)
    with con:
        con.execute("UPDATE copy SET series = 'Lantern', series_number = 1, series_last_number = 3 WHERE work_id = ?", (work,))
    assert hidden("Lantern 4")
    app.post(f"/books/{work}/status", status="read")
    assert not hidden("Lantern 4") and hidden("Lantern 5")


def test_a_book_without_a_series_or_in_any_order_always_shows_everything(add, app, shelf, hidden):
    add("Quillet")
    number = shelf("Lantern", _1="own", _2="own")
    assert not hidden("Quillet") and hidden("Lantern 2")
    app.post(f"/series/{number}/any-order", on=True)
    assert not hidden("Lantern 2")


def test_the_page_of_a_later_book_has_its_texts_only_behind_the_button(app, add, con):
    add("Harbor", series="Lantern", number=1)
    later = add("Zarrow", series="Lantern", number=2, profile_changes={"changes_over_time": "The lamps go out."})
    with con:
        correct(con, later, description="Nobody counts lamps now.")
    page = app.get(f"/books/{later}").text
    before, _, after = page.partition(BUTTON)
    behind, _, rest = after.partition("</details>")
    for text in ("A lamp keeper counts lamps.", "The lamps go out.", "Nobody counts lamps now."):
        assert text in behind and text not in before + rest
    assert "<h2>Description</h2>" not in page and "What it's like" in rest  # the genre, the ratings and the rest stay
    app.post("/books/1/status", status="read")
    page = app.get(f"/books/{later}").text
    assert BUTTON not in page and "The lamps go out." in page and "<h2>Description</h2>" in page


def test_a_pick_hides_its_texts_only_when_a_book_before_it_is_missing(app, shelf, con):
    shelf("Lantern", _1="read", _3="own")
    shelf("Plumwick", "Roe, Bo", _1="read", _2="own")
    with con:
        for work in (2, 4):
            correct(con, work, description=f"Told in book {work}.")
    cards = app.get(app.search()).text.split("<article")[1:]
    [gap] = [card for card in cards if "Lantern 3" in card]
    [following] = [card for card in cards if "Plumwick 2" in card]
    behind = gap.partition(BUTTON)[2].partition("</details>")[0]
    assert "Told in book 2." in behind and "A lamp keeper counts lamps." in behind and gap.count("A lamp keeper") == 1
    assert BUTTON not in following and "A lamp keeper counts lamps." in following and "Told in book 4." in following


def test_a_later_book_without_any_text_has_no_button(app, shelf, con):
    shelf("Lantern", _1="own", _2="own")
    with con:
        con.execute("DELETE FROM profile")
    assert BUTTON not in app.get("/books/2").text


def test_a_search_for_short_stories_hides_what_the_page_of_the_book_hides(app, add):
    stories = {"work_type": "collection", "profile_changes": {"work_type": "collection"}}
    add("Lantern 1", series="Lantern", number=1)
    later = add("Lantern Tales", series="Lantern", number=3, **stories)
    alone = add("Quillet Tales", author="Roe, Bo", **stories)
    path = app.search(short_stories=True)

    def hidden():
        found = {card.split('"')[0]: BUTTON in card for card in app.get(path).text.split('<article class="card" id="book-')[1:]}
        for work, behind in found.items():
            assert behind == (BUTTON in app.get(f"/books/{work}").text)
        return {int(work) for work, behind in found.items() if behind}, set(map(int, found))
    assert hidden() == ({later}, {later, alone})
    for work in (1, add("Lantern 2", series="Lantern", number=2)):
        app.post(f"/books/{work}/status", status="read")
    assert hidden() == (set(), {later, alone})
