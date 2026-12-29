import pytest

from epub_recommender.common.normalize import author_key, series_key, title_key


@pytest.mark.parametrize(("one", "other"), [
    ("The River's Edge", "River’s Edge"),
    ("Quie\u0301t", "Quiet"),
    ("Salt & Smoke", "Salt and Smoke"),
    ("Quiet— A Tale", "Quiet: A Tale"),
    ("Quiet – Loud", "quiet-loud"),
    ("Quiet_ Loud", "Quiet: Loud"),
    ("Quiet [Dramatized Adaptation]", "Quiet"),
    ("Quiet (Unabridged)", "Quiet"),
    ("Quiet: A Novel", "Quiet"),
    ("Quiet (Tor Fantasy)", "Quiet"),
])
def test_spellings_of_one_title_match(one, other):
    assert title_key(one) == title_key(other)


@pytest.mark.parametrize(("one", "other"), [
    ("Quiet", "Quiet II"),
    ("Quiet (Volume 1)", "Quiet (Volume 2)"),
    ("Quiet", "Disquiet"),
    ("!!!", "???"),
    ("A", "The"),
    ("静か", "川"),
    ("(A Novel)", "Quiet"),
])
def test_different_titles_stay_different(one, other):
    assert title_key(one) != title_key(other)


@pytest.mark.parametrize("text", ["A Novel", "The", "[Unabridged]", "!!!", "Series"])
def test_a_key_is_never_empty(text):
    # An empty key would match every other empty key and merge unrelated books.
    assert title_key(text) and series_key(text) and author_key(text)


@pytest.mark.parametrize(("one", "other"), [
    ("The River", "River Series"), ("River Trilogy", "River"), ("The River-Mage Saga", "River Mage"),
])
def test_spellings_of_one_series_match(one, other):
    assert series_key(one) == series_key(other)


def test_series_words_count_when_they_are_part_of_the_name():
    assert series_key("Chronicles of Rain") != series_key("Rain")
    assert series_key("The Saga") == "saga"


@pytest.mark.parametrize(("one", "other"), [
    ("Doe, Ana", "Ana Doe"),
    ("Doe, A. B.", "Doe, AB"),
    ("Doe, A.B.", "Doe, A. B."),
    ("Doe, Ana B.", "doe, Ana B"),
    ("Doe, Jr., A. B.", "Doe Jr., A.B."),
    ("Lee Doe, Ana", "Doe, Ana Lee"),
    ("Doe, Renée", "Doe, Renee"),
])
def test_spellings_of_one_author_match(one, other):
    assert author_key(one) == author_key(other)


@pytest.mark.parametrize(("one", "other"), [("Doe, A.B.", "Doe, A.C."), ("Doe, Ana", "Doe, Anna"), ("Doe, A", "Doe, B")])
def test_different_authors_stay_different(one, other):
    assert author_key(one) != author_key(other)
