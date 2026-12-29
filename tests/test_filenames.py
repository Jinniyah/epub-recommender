import pytest

from epub_recommender.common.filenames import BookName, parse


@pytest.mark.parametrize(("name", "expected"), [
    ("Doe, Ana — Quiet", BookName("Quiet", "Doe, Ana")),
    ("Doe, Ana — River #01 — Quiet", BookName("Quiet", "Doe, Ana", "River", 1)),
    ("Doe, Ana —  River #7 —  Quiet ", BookName("Quiet", "Doe, Ana", "River", 7)),
    ("Doe, Ana — River #07.5 — Quiet", BookName("Quiet", "Doe, Ana", "River", 7.5)),
    ("Doe, Ana — River #0.50 — Quiet", BookName("Quiet", "Doe, Ana", "River", 0.5)),
    ("Doe, Ana — River #00 — Quiet", BookName("Quiet", "Doe, Ana", "River", 0)),
    ("Doe, Ana — Year's Best #2015 — Quiet", BookName("Quiet", "Doe, Ana", "Year's Best", 2015)),
    ("Doe, Ana — River #01-03 — Quiet", BookName("Quiet", "Doe, Ana", "River", 1, 3)),
])
def test_standard_names_are_read(name, expected):
    assert parse(name) == expected


@pytest.mark.parametrize("position", ["#ZZ", "#zz"])
def test_zz_position_is_unknown_and_never_treated_as_first(position):
    book = parse(f"Doe, Ana — River {position} — Quiet")
    assert (book.series, book.number) == ("River", None)


@pytest.mark.parametrize(("prefix", "code", "number"), [
    ("AB01", "AB", 1), ("CD 00", "CD", 0), ("Short Name 01", "Short Name", 1), ("Name 01-03", "Name", 1),
    ("X28", "X", 28),
])
def test_reading_order_prefix_is_read_before_the_author(prefix, code, number):
    book = parse(f"{prefix} - Doe, Ana — River #05 — Quiet")
    assert book == BookName("Quiet", "Doe, Ana", "River", 5, None, code, number)


def test_reading_order_prefix_works_without_a_series():
    assert parse("AB01 - Doe, Ana — Quiet") == BookName("Quiet", "Doe, Ana", order_code="AB", order_number=1)


@pytest.mark.parametrize("title", ["1984 - A Play, Retold", "The #1 Baker", "Baker #3", "River 2 - Home", "Quiet (Book Four)"])
def test_numbers_in_a_title_stay_in_the_title(title):
    assert parse(f"Doe, Ana — {title}") == BookName(title, "Doe, Ana")


@pytest.mark.parametrize(("rest", "series", "title"), [
    ("River #0.5 — Quiet — The Set", "River", "Quiet — The Set"),
    ("River — Lake #01 — Quiet", "River — Lake", "Quiet"),
    ("River #01 — Quiet— #1 Baker", "River", "Quiet— #1 Baker"),
    ("Quiet — Loud", None, "Quiet — Loud"),
])
def test_extra_dashes_belong_to_the_series_or_title(rest, series, title):
    book = parse(f"Doe, Ana — {rest}")
    assert (book.series, book.title) == (series, title)


@pytest.mark.parametrize(("title", "number"), [
    ("Quiet (River Book 3)", 3), ("Quiet (River, Book 3)", 3), ("Quiet (River—Book Three)", 3),
    ("Quiet (River--Book 12)", 12), ("Quiet (River—Book #1)", 1),
])
def test_series_in_brackets_after_the_title_is_read(title, number):
    assert parse(f"Doe, Ana — {title}") == BookName("Quiet", "Doe, Ana", "River", number)


def test_placeholder_author_is_unknown_but_the_title_is_kept():
    assert parse("Unknown, Unknown — Quiet") == BookName("Quiet")


def test_accents_typed_two_ways_give_the_same_name():
    assert parse("Doe, Ana — Quie\u0301t") == parse("Doe, Ana — Qui\u00e9t")


@pytest.mark.parametrize("name", ["", "Quiet", "Quiet_ The Start_nodrm", "Quiet - Doe, Ana", "Quiet — The Start",
                                  "Doe, Ana — ", "Doe, Ana"])
def test_other_names_are_not_guessed_at(name):
    assert parse(name) is None
