import pytest
from builders import add_copy

from epub_recommender import catalog, series, series_numbers
from epub_recommender.common.authorities import Place
from epub_recommender.common.csv_files import read_csv, write_csv
from epub_recommender.common.normalize import author_key
from epub_recommender.errors import AppError


@pytest.fixture
def path(tmp_path):
    return tmp_path / "numbers.csv"


@pytest.fixture
def add(con):
    def run(title, name="Lantern", number=None, **values):
        count = con.execute("SELECT count(*) FROM copy").fetchone()[0]
        return add_copy(con, **{"path": f"{count}.epub", "title": title, "title_source": "filename", "author": "Doe, Ann",
                                "series": name, "series_number": number} | values)
    return run


@pytest.fixture
def scan(con, path):
    """What a scan does with the list. Returns how many books are waiting for an answer."""
    def run():
        series_numbers.apply_edits(con, path)
        catalog.update_works(con)
        series.place_works(con)
        return series_numbers.update_list(con, path)
    return run


@pytest.fixture
def look_up(con, scan):
    """Scan, ask services that answer with these places, then list what they said."""
    def run(**places):
        scan()
        asked = []

        def service(place):
            def ask(title, last_name):
                asked.append((title, last_name))
                if isinstance(place, Exception):
                    raise place
                return place
            return ask
        series_numbers.run(con, {name: service(place) for name, place in places.items()}, lambda *progress: None)
        scan()
        return asked
    return run


@pytest.fixture
def answer(path, scan):
    def run(number, **cells):
        rows = read_csv(path)
        for row in rows:
            if row[series_numbers.NUMBER] == number:
                row.update({getattr(series_numbers, column): value for column, value in cells.items()})
        write_csv(path, series_numbers.COLUMNS, rows)
        return scan()
    return run


def one_book(con):
    """The reader's yes, in the match list, that the copies of Plumwick are one book."""
    con.execute("INSERT INTO match_decision (author_key, one_title, other_title, same_book) VALUES (?, 'plumwick', 'plumwick', 1)",
                (author_key("Doe, Ann"),))


def number(con):
    return tuple(con.execute("SELECT series_number, series_number_source FROM work").fetchone())


def test_only_owned_books_at_an_unknown_place_are_looked_up_and_only_once(add, look_up):
    add("Plumwick")
    add("Fennimore", number=1)
    add("Ottermere", name=None)
    add("Zarrow", status="missing")
    add("Quillets", number=1, series_last_number=3)
    assert look_up(ISFDB=Place()) == [("Plumwick", "Doe")]
    assert look_up(ISFDB=Place(), Wikidata=Place()) == [("Plumwick", "Doe")]  # only the service that wasn't asked yet


def test_a_suggestion_is_used_only_after_a_yes(con, add, path, look_up, answer):
    add("Plumwick")
    look_up(ISFDB=Place("The Lanterns", 3), Wikidata=Place("Lantern", 3))
    [row] = read_csv(path)
    assert (row[series_numbers.NUMBER], row[series_numbers.SAID_BY]) == ("3", "ISFDB: The Lanterns #3; Wikidata: Lantern #3")
    assert number(con) == (None, None)
    assert answer("3", ANSWER="yes") == 0
    assert number(con) == (3, "authority")
    assert answer("3", ANSWER="") == 1
    assert number(con) == (None, None)


def test_a_no_isnt_asked_again(con, add, look_up, answer, scan):
    add("Plumwick")
    look_up(ISFDB=Place("Lantern", 3))
    assert (answer("3", ANSWER="no"), scan(), number(con)) == (0, 0, (None, None))


def test_only_one_of_two_different_numbers_can_be_right(con, add, path, look_up, answer):
    add("Plumwick")
    look_up(ISFDB=Place("Lantern", 3), Wikidata=Place("Lakes", 12))
    assert len(read_csv(path)) == 2
    assert answer("12", ANSWER="yes") == 0  # the other one doesn't need an answer any more
    with pytest.raises(AppError, match="a yes for two numbers"):
        answer("3", ANSWER="yes")
    assert number(con) == (12, "authority")


def test_a_number_in_a_file_name_goes_before_an_accepted_one(con, add, path, look_up, answer, scan):
    add("Plumwick")
    look_up(ISFDB=Place("Lantern", 3))
    answer("3", ANSWER="yes")
    con.execute("UPDATE copy SET series_number = 4, series_source = 'filename'")
    scan()
    assert number(con) == (4, "filename") and read_csv(path) == []


@pytest.mark.parametrize("numbers", [(2, 1), (1, 2)])
def test_copies_that_disagree_about_the_number_wait_for_an_answer(con, add, path, scan, answer, numbers):
    for number_said in numbers:
        add("Plumwick", number=number_said)
    one_book(con)
    assert (scan(), number(con)) == (1, (None, None))
    assert [(row[series_numbers.NUMBER], row[series_numbers.SAID_BY]) for row in read_csv(path)] == [
        ("1", "Your copies: Lantern #1"), ("2", "Your copies: Lantern #2")]
    assert (answer("1", ANSWER="yes"), number(con)) == (0, (1, "authority"))
    assert (scan(), number(con)) == (0, (1, "authority"))
    assert (answer("1", ANSWER="no"), number(con)) == (1, (None, None))
    assert (answer("2", ANSWER="no"), number(con)) == (0, (None, None))


def test_a_disputed_number_isnt_asked_about_after_the_copies_agree(con, add, path, scan):
    add("Plumwick", number=2, series_source="filename")
    add("Plumwick", number=1, series_source="libib")
    one_book(con)
    assert scan() == 1
    con.execute("UPDATE copy SET series_number = 1")
    assert (scan(), number(con), read_csv(path)) == (0, (1, "filename"), [])


def test_a_missing_copy_doesnt_dispute_the_number(con, add, scan):
    add("Plumwick", number=2, status="missing")
    add("Plumwick", number=1, series_source="filename")
    one_book(con)
    assert (scan(), number(con)) == (0, (1, "filename"))


def test_a_number_set_by_hand_isnt_disputed(con, add, scan):
    add("Plumwick")
    scan()
    con.execute("UPDATE work SET series_number = 9, series_number_source = 'manual'")
    con.execute("UPDATE copy SET series_number = 2")
    add("Plumwick", number=1, series_source="libib")
    one_book(con)
    assert (scan(), number(con)) == (0, (9, "manual"))


def test_a_changed_book_id_is_refused(add, look_up, answer):
    add("Plumwick")
    look_up(ISFDB=Place("Lantern", 3))
    with pytest.raises(AppError, match="was changed"):
        answer("3", BOOK="x")


@pytest.mark.parametrize("error", [TimeoutError(), ValueError(), KeyError()])
def test_a_service_that_fails_is_asked_again_later(con, add, look_up, error):
    add("Plumwick")
    assert look_up(ISFDB=error) == [("Plumwick", "Doe")]
    assert look_up(ISFDB=Place()) == [("Plumwick", "Doe")]


def test_a_service_that_keeps_failing_stops_the_lookup(add, look_up):
    for title in ("Plumwick", "Quillet", "Zarrow", "Ottermere"):
        add(title)
    with pytest.raises(AppError, match="ISFDB isn't answering"):
        look_up(ISFDB=TimeoutError())


def test_the_real_services_are_asked_through_their_own_connection(monkeypatch):
    monkeypatch.setattr(series_numbers.Web, "get", lambda self, url, params: "")
    assert set(series_numbers.ask_services()) == {"ISFDB", "Wikidata"}
    assert series_numbers.ask_services()["ISFDB"]("Plumwick", "Doe") == Place()
