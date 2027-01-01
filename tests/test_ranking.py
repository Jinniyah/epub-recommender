import copy

import pytest

from epub_recommender import profiles
from epub_recommender.ranking import MOST_STANDING, rank
from epub_recommender.tastes import Adjustment

HARBOR, LANTERN, QUILLET = 1, 2, 3


@pytest.fixture
def book(profile):
    """A made-up profile with some scales and other fields changed."""
    def make(scores=None, **changes):
        made = copy.deepcopy(profile) | changes
        for scale, value in (scores or {}).items():
            made["scores"][scale]["value"] = value
        return made
    return make


@pytest.fixture
def ranked(silent):
    """The picks for these books, best first."""
    def run(books, *adjustments, loved=None, **wanted):
        return rank(books, silent | wanted, adjustments, loved)
    return run


def order(picks):
    return [pick.work_id for pick in picks]


def wish(scale, lowest, highest, importance="main wish"):
    return {"scale": scale, "lowest": lowest, "highest": highest, "importance": importance}


def test_books_closer_to_the_level_asked_for_come_first(book, ranked):
    books = {HARBOR: book({"humor_level": 0}), LANTERN: book({"humor_level": 3}), QUILLET: book({"humor_level": 1})}
    picks = ranked(books, scales=[wish("humor_level", 2, 3)])
    assert order(picks) == [LANTERN, QUILLET, HARBOR]
    assert picks[0].why[0].startswith("humor level: comedy") and picks[2].but == ["humor level: none"]


def test_the_main_wish_weighs_more_than_one_that_is_only_if_possible(book, ranked):
    books = {HARBOR: book({"humor_level": 3, "politics": 3}), LANTERN: book({"humor_level": 0, "politics": 0})}
    funny, calm = wish("humor_level", 3, 3), wish("politics", 0, 0, "if possible")
    assert order(ranked(books, scales=[funny, calm])) == [HARBOR, LANTERN]


def test_another_genre_is_a_near_miss_and_never_removed(book, ranked):
    books = {HARBOR: book(genre_primary="horror"), QUILLET: book(genre_primary="mystery"),
             LANTERN: book(genre_primary="science fiction", genre_secondary=["mystery"])}
    picks = ranked(books, genres=["mystery"])
    assert order(picks) == [QUILLET, LANTERN, HARBOR]
    assert [pick.why + pick.but for pick in picks] == [
        ["mystery"], ["near miss: science fiction with mystery"], ["near miss: horror"]]


def test_content_to_avoid_outweighs_missing_the_main_wish(book, ranked):
    books = {HARBOR: book({"humor_level": 3}, content_warnings=["animal harm"]), LANTERN: book()}
    picks = ranked(books, scales=[wish("humor_level", 3, 3)], avoid=["animal harm"])
    assert order(picks) == [LANTERN, HARBOR] and picks[1].but == ["has animal harm"]


@pytest.mark.parametrize(("wanted", "fits"), [
    ({"tones": ["eerie"]}, {"tone": ["eerie"]}),
    ({"styles": ["lyrical"]}, {"style": ["lyrical"]}),
    ({"humor_styles": ["gentle"]}, {"humor_style": ["gentle"]}),
    ({"worlds": ["our world"]}, {"world": "our world"}),
    ({"eras": ["past"]}, {"era": "past"}),
    ({"endings": ["tragic"]}, {"ending": "tragic"}),
    ({"lengths": ["short"]}, {"length": "short"}),
    ({"subjects": ["food"]}, {"nonfiction": {"subject": "food", "kind": "narrative", "depth": "introduction"}}),
])
def test_every_other_wish_counts_and_gives_its_reason(book, ranked, wanted, fits):
    picks = ranked({HARBOR: book(), LANTERN: book(**fits)}, **wanted)
    assert order(picks) == [LANTERN, HARBOR] and picks[0].why


@pytest.mark.parametrize(("unwanted", "has"), [
    ({"not_genres": ["horror"]}, {"genre_primary": "horror"}),
    ({"not_tones": ["bleak"]}, {"tone": ["bleak"]}),
    ({"not_styles": ["dense"]}, {"style": ["dense"]}),
    ({"not_humor_styles": ["dark"]}, {"humor_style": ["dark"]}),
])
def test_what_isnt_wanted_moves_a_book_down(book, ranked, unwanted, has):
    picks = ranked({HARBOR: book(**has), LANTERN: book()}, **unwanted)
    assert order(picks) == [LANTERN, HARBOR] and picks[1].but


def test_an_unknown_ending_isnt_held_against_a_book(book, ranked):
    books = {HARBOR: book(ending="tragic"), LANTERN: book(ending="unknown")}
    assert order(ranked(books, endings=["happy"])) == [LANTERN, HARBOR]


def test_standing_tastes_order_books_that_fit_the_request_equally(book, ranked):
    books = {HARBOR: book({"politics": 3}), LANTERN: book(tone=["whimsical"]), QUILLET: book()}
    picks = ranked(books, Adjustment("you like whimsical", ("tone:whimsical",), "more"), Adjustment("no politics", ("politics",), "less"))
    assert order(picks) == [LANTERN, QUILLET, HARBOR]
    assert (picks[0].why, picks[2].but) == (["you like whimsical"], ["no politics"])


def test_the_same_reason_twice_is_told_once(book, ranked):
    turn_off = Adjustment("no politics", ("politics",), "less")
    said = Adjustment("too political", ("politics",), "less", intro="you've said before:")
    assert ranked({HARBOR: book({"politics": 3})}, turn_off, turn_off, said, said)[0].but == [
        "no politics", "you've said before: too political"]


def test_the_request_goes_before_a_standing_turn_off(book, ranked):
    political = {HARBOR: book({"politics": 3}), LANTERN: book()}
    turn_off = Adjustment("politics", ("politics",), "less")
    picks = ranked(political, turn_off, scales=[wish("politics", 2, 3)])
    assert order(picks) == [HARBOR, LANTERN] and picks[0].but == []


def test_a_reason_given_in_this_search_counts_even_for_what_was_asked(book, ranked):
    books = {HARBOR: book({"politics": 3}), LANTERN: book({"politics": 2})}
    reason = Adjustment("so much politics", ("politics",), "less", strength=4, level=3, standing=False, only_lowers=True)
    assert order(ranked(books, reason, scales=[wish("politics", 2, 3)])) == [LANTERN, HARBOR]


def test_many_tastes_together_stay_below_one_main_wish(book, ranked):
    likes = [Adjustment(tone, (f"tone:{tone}",), "more") for tone in ("dark", "epic", "eerie", "bleak")]
    books = {HARBOR: book(tone=["dark", "epic", "eerie", "bleak"]), LANTERN: book({"humor_level": 3})}
    assert order(ranked(books, *likes, scales=[wish("humor_level", 3, 3)])) == [LANTERN, HARBOR]
    assert ranked({HARBOR: books[HARBOR]}, *likes)[0].score <= MOST_STANDING


def test_a_book_like_a_loved_one_gets_a_little_more(book, ranked):
    loved = {"Ottermere": book({"humor_level": 3}, genre_primary="horror", tone=["eerie"])}
    books = {HARBOR: book(), LANTERN: book({"humor_level": 2}, genre_primary="horror", tone=["eerie"])}
    picks = ranked(books, loved=loved)
    assert order(picks) == [LANTERN, HARBOR] and picks[0].why == ["like Ottermere, which you love"]


def test_an_unsure_profile_only_ever_lowers_a_book(book, ranked):
    sure, unsure = book(genre_primary="mystery"), book(genre_primary="mystery", confidence=0.2)
    assert order(ranked({HARBOR: unsure, LANTERN: sure}, genres=["mystery"])) == [LANTERN, HARBOR]
    [bad] = ranked({HARBOR: book(genre_primary="horror", confidence=0.2)}, genres=["mystery"])
    [good] = ranked({HARBOR: book(genre_primary="horror")}, genres=["mystery"])
    assert bad.score == good.score


def test_the_same_request_always_gives_the_same_order(book, ranked):
    books = {number: book() for number in (QUILLET, HARBOR, LANTERN)}
    assert order(ranked(books)) == [HARBOR, LANTERN, QUILLET]


def test_the_romance_pairing_never_changes_the_order(book, ranked):
    books = {number: book({"romance": 2}, romance_pairing=[{"pairing": pairing, "role": "main"}])
             for number, pairing in enumerate(profiles.PAIRINGS)}
    assert len({pick.score for pick in ranked(books, scales=[wish("romance", 2, 3)])}) == 1


def test_a_higher_place_on_the_tbr_list_gives_a_bigger_boost_and_the_reason_says_so(book, silent):
    books = {HARBOR: book(), LANTERN: book(), QUILLET: book()}
    picks = rank(books, silent, listed={QUILLET: 1.0, LANTERN: 0.75})
    assert order(picks) == [QUILLET, LANTERN, HARBOR]
    assert ["it's on your TBR list" in pick.why for pick in picks] == [True, True, False]


@pytest.mark.parametrize("wanted, fits, not_quite", [
    ({"genres": ["mystery"]}, {"genre_primary": "mystery"}, {"genre_primary": "horror", "genre_secondary": ["mystery"]}),
    ({"genres": ["mystery"]}, {"genre_primary": "mystery"}, {"genre_primary": "horror"}),
    ({"tones": ["whimsical"]}, {"tone": ["whimsical"]}, {"tone": ["dark"]}),
])
def test_a_listed_book_that_doesnt_fit_the_request_never_passes_one_that_does(book, silent, wanted, fits, not_quite):
    books = {HARBOR: book(**{"genre_secondary": []} | not_quite), LANTERN: book(**{"genre_secondary": []} | fits)}
    assert order(rank(books, silent | wanted, listed={HARBOR: 1.0})) == [LANTERN, HARBOR]


def test_the_tbr_list_doesnt_lift_a_book_with_something_the_reader_wants_to_avoid(book, silent):
    [warned] = rank({HARBOR: book(content_warnings=["torture"])}, silent | {"avoid": ["torture"]}, listed={HARBOR: 1.0})
    assert warned.why == []
