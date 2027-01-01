import json

import pytest
from builders import add_copy, add_row

from epub_recommender import catalog, filters, names, profiles, tastes
from epub_recommender.config import Preferences
from epub_recommender.tastes import amount, traits_in


@pytest.fixture
def book(con, profile):
    """Add an owned book by title and author, with a profile unless `described` is False."""
    def add(title, author="Doe, Ann", described=True, **changes):
        add_copy(con, path=f"{author} {title}.epub", title=title, title_source="filename", author=author,
                 author_source="filename")
        catalog.update_works(con)
        work = con.execute("SELECT work_id FROM copy ORDER BY id DESC LIMIT 1").fetchone()[0]
        if described:
            add_row(con, "profile", work_id=work, data=json.dumps(profile | changes), model="pretend",
                    prompt_version=profiles.VERSION)
        return work
    return add


@pytest.mark.parametrize(("phrase", "traits"), [
    ("dry, sarcastic humor", {"humor_style:dry / sarcastic"}),
    ("slapstick or silly humor", {"humor_style:slapstick / silly"}),
    ("dark humor", {"humor_style:dark"}),
    ("dark books", {"tone:dark"}),
    ("funny", {"humor_level"}),
    ("Heavy Politics", {"politics"}),
    ("too much swearing", {"profanity"}),
    ("romance", {"romance"}),
    ("cozy fantasy", {"genre:cozy fantasy", "tone:cozy"}),
    ("mystery", {"genre:mystery", "genre:cozy mystery"}),
    ("political satire", {"politics", "genre:humor / satire"}),
    ("animal harm", {"content_warnings:animal harm"}),
    ("talking teapots", set()),
])
def test_phrases_are_matched_to_the_words_that_profiles_use(phrase, traits):
    assert set(traits_in(phrase)) == traits


def test_a_genre_word_means_the_whole_family():
    assert {"genre:epic fantasy", "genre:romantasy"} <= set(traits_in("fantasy"))
    assert {"genre:space opera", "genre:science fiction"} <= set(traits_in("science fiction"))


def test_every_trait_can_be_looked_up_in_a_profile(profile):
    for family, genres in tastes.FAMILIES.items():
        assert set(genres) <= set(profiles.GENRES), family
    assert set(tastes.SCALES.values()) <= set(profiles.SCALES)
    phrases = [*tastes.FAMILIES, *tastes.SCALES, *profiles.GENRES, *profiles.TONES, *profiles.STYLES, *profiles.WARNINGS,
               *(f"{style} humor" for style in profiles.HUMOR_STYLES)]
    for phrase in phrases:
        assert all(amount(profile, trait) in (0, 0.5, 1) for trait in traits_in(phrase))


def test_a_second_genre_counts_half_and_scales_count_from_their_level(profile):
    profile |= {"genre_primary": "horror", "genre_secondary": ["mystery"]}
    assert [amount(profile, f"genre:{genre}") for genre in ("horror", "mystery", "crime")] == [1, 0.5, 0]
    profile["scores"]["violence"]["value"] = 2
    assert [amount(profile, "violence", level) for level in (1, 2, 3)] == [1, 1, 0]


def test_likes_and_turn_offs_become_adjustments_and_unknown_words_are_reported(con):
    found = tastes.read(con, Preferences(likes=("lyrical",), turn_offs=("politics", "talking teapots")))
    assert [(item.label, item.traits, item.wants) for item in found.adjustments] == [
        ("you like lyrical", ("style:lyrical",), "more"), ("you'd rather not have politics", ("politics",), "less")]
    assert len(found.problems) == 1 and "talking teapots" in found.problems[0]


@pytest.mark.parametrize("phrase", ["no romance", "not too sad", "less violence"])
def test_a_negative_phrase_is_reported_instead_of_read_the_wrong_way_round(con, phrase):
    found = tastes.read(con, Preferences(likes=(phrase,)))
    assert found.adjustments == [] and "turn_offs" in found.problems[0]


def test_loved_books_are_found_like_file_names_or_by_title(con, book):
    book("Harbor", hook="The right one.")
    book("Harbor", author="Roe, Bo")
    book("Quillet")
    book("Plumwick", described=False)
    names.add_person_alias(con, names.find_person(con, "Doe, Ann"), "Poe, Cy")
    found = tastes.read(con, Preferences(loved_books=("Poe, Cy — Lantern #01 — The Harbor", "quillet", "Plumwick", "Zarrow")))
    assert list(found.loved) == ["The Harbor", "quillet"] and found.loved["The Harbor"]["hook"] == "The right one."
    assert found.problems == ['"Plumwick" in loved_books has no profile yet.', '"Zarrow" in loved_books wasn\'t found.']


def test_a_loved_book_counts_as_read(con, book, silent):
    series = add_row(con, "series", name="Lantern")
    loved, following, other = book("Harbor"), book("Quillet"), book("Plumwick")
    con.execute("UPDATE work SET series_id = ? WHERE id IN (?, ?)", (series, loved, following))
    preferences = Preferences(loved_books=("Harbor",))
    assert set(filters.choose(con, silent, preferences).profiles) == {following, other}
    assert set(filters.choose(con, silent | {"mode": "continue"}, preferences).profiles) == {following}
