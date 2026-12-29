import pytest

from epub_recommender.common.matcher import identify, near_matches


def key(author, title, **more):
    return identify(author, title, **more).key


def test_copies_with_different_spellings_are_the_same_book():
    assert key("Doe, A. B.", "The Quiet Lake") == key("AB Doe", "Quiet Lake (Unabridged)")


def test_the_same_title_by_another_author_is_another_book():
    assert key("Doe, Ana", "Quiet") != key("Roe, Ben", "Quiet")


def test_a_book_without_an_author_is_never_matched():
    assert identify(None, "Quiet") is None


def test_pen_names_match_through_the_alias_list():
    aliases = {"ben roe": "ana doe"}
    assert key("Roe, Ben", "Quiet", aliases=aliases) == key("Doe, Ana", "Quiet", aliases=aliases)


def test_near_titles_are_suggested_but_never_merged():
    one, other = identify("Doe, Ana", "The Quiet Lakes"), identify("Doe, Ana", "The Quiet Lake")
    assert one.key != other.key
    [match] = near_matches([one, other, other])
    assert {match.one, match.other} == {one.key, other.key} and match.score > 90


def test_a_title_with_a_subtitle_added_is_suggested():
    books = [identify("Doe, Ana", title) for title in ("Quiet Lake", "Quiet Lake: A Long Walk Home in the Rain", "Quiet")]
    [match] = near_matches(books)
    assert match.one.title == "quiet lake"


def test_best_suggestions_come_first():
    titles = ["Quiet Lake Shore", "Quiet Lake Shores", "Quiet Lake Snores"]
    scores = [match.score for match in near_matches(identify("Doe, Ana", title) for title in titles)]
    assert len(scores) == 3 and scores == sorted(scores, reverse=True)


@pytest.mark.parametrize(("one", "other"), [
    ({"title": "Quiet Lake"}, {"title": "Quiet Lake II"}),
    ({"title": "Quiet Lake Volume 1"}, {"title": "Quiet Lake Volume 2"}),
    ({"title": "Quiet Lake", "series": "Lakes", "number": 1}, {"title": "Quiet Lakes", "series": "The Lakes", "number": 2}),
    ({"title": "Quiet Lake"}, {"title": "Loud Mountain"}),
    ({"title": "Quiet Lake"}, {"title": "Quiet Lakes", "author": "Roe, Ben"}),
])
def test_different_books_are_not_suggested(one, other):
    assert near_matches([identify(**{"author": "Doe, Ana"} | one), identify(**{"author": "Doe, Ana"} | other)]) == []


def test_an_unknown_series_position_does_not_rule_out_a_match():
    books = [identify("Doe, Ana", "Quiet Lake", "Lakes", 1), identify("Doe, Ana", "Quiet Lakes", "Lakes", None)]
    assert len(near_matches(books)) == 1
