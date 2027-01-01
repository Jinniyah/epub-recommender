import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import picks
from epub_recommender.ranking import Pick


@pytest.fixture
def lantern(con):
    return add_row(con, "series", name="Lantern")


@pytest.fixture
def add(con):
    """Add an owned book, in a series if a number is given ("?" for an unknown place). Returns its ID."""
    def add(title, series=None, number=None, *, last=None, owned=True, read=False, work_type=None, author=None):
        place = {} if series is None else {"series_id": series, "series_number": None if number == "?" else number}
        work = add_work(con, title, work_type=work_type, **place)
        add_copy(con, work_id=work, path=f"{work}.epub", status="present" if owned else "missing",
                 **({"series": "Any", "series_number": number, "series_last_number": last} if last else {}))
        if read:
            add_row(con, "reading_event", work_id=work, kind="finished", source="manual")
        if author:
            person = con.execute("SELECT id FROM person WHERE name = ?", (author,)).fetchone()
            person = person[0] if person else add_row(con, "person", name=author)
            add_row(con, "work_author", work_id=work, person_id=person)
        return work
    return add


def ranked(*works):
    return [Pick(work, 10 - place, [], []) for place, work in enumerate(works)]


@pytest.fixture
def left(con, silent):
    """The works that stay, when these are ranked in this order."""
    def left(*works, loved=(), **wanted):
        return [pick.work_id for pick in picks.in_reading_order(con, ranked(*works), silent | wanted, loved)]
    return left


def test_a_new_series_is_only_shown_by_its_first_book(add, lantern, left):
    two, one, alone = add("Two", lantern, 2), add("One", lantern, 1), add("Quillet")
    assert left(two, alone, one) == [alone, one]


def test_a_prequel_comes_first(add, lantern, left):
    one, before = add("One", lantern, 1), add("Before", lantern, 0.5)
    assert left(one, before) == [before]


def test_a_series_whose_first_book_isnt_owned_isnt_shown(add, lantern, left):
    works = add("One", lantern, 1, owned=False), add("Four", lantern, 4)
    assert left(works[1]) == []


def test_a_book_at_an_unknown_place_is_never_taken_for_the_first(add, lantern, left):
    assert left(add("Somewhere", lantern, "?")) == []


def test_a_collection_is_never_the_start_unless_short_stories_were_asked_for(add, lantern, left):
    stories, one = add("Tales", lantern, 0.5, work_type="collection"), add("One", lantern, 1)
    assert left(stories, one) == [one]
    assert left(stories, short_stories=True) == [stories]


def test_a_started_series_goes_on_after_the_last_book_read(add, lantern, left):
    works = [add("One", lantern, 1), add("Two", lantern, 2, read=True), add("Three", lantern, 3), add("Four", lantern, 4)]
    assert left(works[0], works[3], works[2]) == [works[2]]


@pytest.fixture
def notes(con, silent):
    """The note on each of these works that stays."""
    def notes(*works, loved=()):
        return [pick.note for pick in picks.in_reading_order(con, ranked(*works), silent, loved)]
    return notes


@pytest.mark.parametrize(("read", "number", "missing"), [(1, 3, "Book 2 comes"), (1, 2.5, "Book 2 comes"), (0.5, 2, "Book 1 comes"),
                                                         (1, 5, "3 books come before this, starting with book 2,")])
def test_the_pick_says_so_if_a_book_in_between_is_missing(add, lantern, notes, read, number, missing):
    add("Read", lantern, read, read=True)
    [note] = notes(add("Following", lantern, number))
    assert note.startswith(missing) and "can't find" in note


@pytest.mark.parametrize(("read", "number"), [(2, 3), (2, 2.5), (2.5, 3)])
def test_the_next_book_in_line_has_no_note(add, lantern, notes, read, number):
    add("Read", lantern, read, read=True)
    assert notes(add("Following", lantern, number)) == [""]


def test_a_book_known_but_not_owned_is_missing_too(add, lantern, notes):
    add("One", lantern, 1, read=True), add("Two", lantern, 2, owned=False)
    assert notes(add("Three", lantern, 3))[0].startswith("Book 2 comes")


def test_owned_short_stories_in_between_arent_called_missing(add, lantern, notes):
    add("One", lantern, 1, read=True), add("Tales", lantern, 2, work_type="collection")
    assert notes(add("Three", lantern, 3)) == [""]


def test_nothing_is_missing_after_an_omnibus_or_outside_a_series(add, lantern, notes):
    add("All Three", lantern, 1, last=3, read=True)
    assert notes(add("Four", lantern, 4), add("Quillet")) == ["", ""]


def test_a_loved_book_counts_as_read(add, lantern, left):
    one, two = add("One", lantern, 1), add("Two", lantern, 2)
    assert left(two, loved={one}) == [two]


def test_the_readers_own_start_goes_first_until_the_series_is_started(con, add, lantern, left):
    one, two, three = add("One", lantern, 1), add("Two", lantern, 2), add("Three", lantern, 3)
    con.execute("UPDATE series SET entry_work_id = ?", (two,))
    assert left(one, two, three) == [two]
    add_row(con, "reading_event", work_id=two, kind="finished", source="manual")
    assert left(one, three) == [three]


def test_the_start_of_a_universe_holds_for_all_its_series(con, add, lantern, left):
    universe = add_row(con, "series", name="Zarrow")
    con.execute("UPDATE series SET parent_id = ? WHERE id = ?", (universe, lantern))
    other = add_row(con, "series", name="Quillet", parent_id=universe)
    lamp, start, following = add("Lamp", lantern, 1), add("Start", other, 1), add("Following", other, 2)
    assert left(lamp, start) == [lamp, start]
    con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (start, universe))
    assert left(lamp, start) == [start]
    add_row(con, "reading_event", work_id=start, kind="finished", source="manual")
    assert left(lamp, following) == [lamp, following]


def test_an_omnibus_isnt_shown_once_its_books_were_read_separately(add, lantern, left):
    omnibus = add("All Three", lantern, 1, last=3)
    for number in (1, 2, 3):
        add(f"Part {number}", lantern, number, read=True)
    four = add("Four", lantern, 4)
    assert left(omnibus, four) == [four]


def test_after_an_omnibus_the_series_goes_on_behind_its_last_book(add, lantern, left):
    add("All Three", lantern, 1, last=3, read=True)
    assert left(add("Two", lantern, 2), four := add("Four", lantern, 4)) == [four]


def test_one_book_goes_before_an_omnibus_that_starts_at_the_same_place(add, lantern, left):
    omnibus, one = add("All Three", lantern, 1, last=3), add("One", lantern, 1)
    assert left(omnibus, one) == [one]


def test_six_picks_and_at_most_two_by_one_author(con, add):
    by_doe = [add(f"Harbor {number}", author="Doe, Ann") for number in range(4)]
    others = [add(f"Lantern {number}") for number in range(6)]
    shown = [pick.work_id for pick in picks.fill(con, ranked(*by_doe, *others))]
    assert shown == by_doe[:2] + others[:4]


def test_the_next_best_takes_the_place_of_a_pick_that_is_gone(con, add):
    by_doe = [add(f"Harbor {number}", author="Doe, Ann") for number in range(3)]
    others = [add(f"Lantern {number}") for number in range(6)]
    everything = ranked(*by_doe, *others)
    shown = [pick.work_id for pick in picks.fill(con, everything)]
    kept = shown[1:]
    assert [pick.work_id for pick in picks.fill(con, everything, kept, gone={shown[0]})] == [by_doe[2]]
    kept = [work for work in shown if work != others[0]]
    assert [pick.work_id for pick in picks.fill(con, everything, kept, gone={others[0]})] == [others[4]]


@pytest.fixture
def offered(con, silent):
    """Which copy is offered of a work with these copies, given as (medium, version)."""
    def offered(*copies, prefer_cleaned=False, **wanted):
        work = add_work(con)
        for medium, version in copies:
            number = con.execute("SELECT count(*) FROM copy").fetchone()[0]
            add_copy(con, work_id=work, path=f"{number}.x", medium=medium, version_kind=version)
        copy = picks.best_copy(con, work, silent | wanted, prefer_cleaned)
        return copy["medium"], copy["version_kind"]
    return offered


def test_the_cleaned_copy_is_offered_by_the_setting_or_the_request(offered):
    both = ("ebook", "original"), ("ebook", "cleaned")
    assert offered(*both) == both[0]
    assert offered(*both, prefer_cleaned=True) == both[1]
    assert offered(*both, version="cleaned") == both[1]
    assert offered(*both, prefer_cleaned=True, version="original") == both[0]
    assert offered(both[0], version="cleaned") == both[0]  # there is no other


def test_the_copy_has_the_format_asked_for(offered):
    assert offered(("ebook", "original"), ("audiobook", "cleaned"), format="audio") == ("audiobook", "cleaned")


def test_a_dramatization_is_offered_only_if_there_is_nothing_else(offered):
    assert offered(("audiobook", "dramatized"), ("physical", "original")) == ("physical", "original")
    assert offered(("audiobook", "dramatized")) == ("audiobook", "dramatized")


def test_show_more_goes_on_in_the_same_order_and_brings_back_who_was_passed_over(con, add):
    by_doe = [add(f"Harbor {number}", author="Doe, Ann") for number in range(3)]
    others = [add(f"Lantern {number}") for number in range(6)]
    everything = ranked(*by_doe, *others)
    first, more = picks.pages(con, everything, 1)
    assert [pick.work_id for pick in more] == [by_doe[2], *others[4:]]
    assert picks.pages(con, everything, 2) == ([*first, *more], [])


def test_the_readers_start_still_counts_when_only_another_book_was_turned_down(con, add, lantern, left):
    works = [add(title, lantern, number) for number, title in enumerate(("One", "Two", "Three"), 1)]
    add_row(con, "reading_event", work_id=works[0], kind="didnt_finish", source="manual")
    assert left(*works) == [works[1]]
    con.execute("UPDATE series SET entry_work_id = ?", (works[2],))
    assert left(*works) == [works[2]] and picks.next_in_series(con).get(lantern) == (works[2], "")


def test_a_universe_goes_on_when_its_start_was_turned_down(con, add, lantern, left):
    part = add_row(con, "series", name="Zarrow", parent_id=lantern)
    start, other = add("Start", lantern, 1), add("Other", part, 1)
    con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (start, lantern))
    assert left(other) == []
    add_row(con, "reading_event", work_id=start, kind="didnt_finish", source="manual")
    assert left(other) == [other]


def test_the_start_of_a_universe_goes_before_every_series_in_it_until_one_is_started(con, add, lantern, left):
    parts = [add_row(con, "series", name=name, parent_id=lantern) for name in ("Zarrow", "Quillet")]
    works = own, one, two, other = [add("Own", lantern, 1), add("One", parts[0], 1), add("Two", parts[0], 2), add("Other", parts[1], 1)]
    con.execute("UPDATE series SET entry_work_id = ? WHERE id = ?", (two, lantern))
    assert left(*works) == [two]
    assert picks.next_in_series(con) == dict.fromkeys((lantern, *parts), (two, ""))
    add_row(con, "reading_event", work_id=other, kind="finished", source="manual")
    assert left(*works) == [own, one]
    assert picks.next_in_series(con) == {lantern: (own, ""), parts[0]: (one, "")}


def test_a_loved_book_from_the_settings_counts_as_read_everywhere(con, add, lantern, left):
    one, two, three, four = (add(title, lantern, number) for number, title in enumerate(("One", "Two", "Three", "Four"), 1))
    assert left(one, two, three, four, loved={one}) == [two] and picks.next_in_series(con, {one}) == {lantern: (two, "")}
    assert picks.next_owned(con, two, {one, three}) == (four, "")
    assert not picks.gives_away(con, two, {one}) and picks.gives_away(con, two)
