import pytest

from epub_recommender import chips
from epub_recommender.errors import AppError


def scale(name, lowest, highest):
    return {"scale": name, "lowest": lowest, "highest": highest, "importance": "main wish"}


@pytest.mark.parametrize("name, lowest, highest, label", [
    ("politics", 0, 1, "Not political"),
    ("politics", 0, 0, "Not political"),
    ("violence", 0, 0, "No violence"),
    ("violence", 0, 1, "Little violence"),
    ("humor_level", 2, 3, "Funny"),
    ("reading_weight", 1, 2, "Reading weight 1 to 2 of 3"),
])
def test_a_wished_level_is_told_in_words(silent, name, lowest, highest, label):
    assert chips.shown(silent | {"scales": [scale(name, lowest, highest)]}) == [(f"scales:{name}", label)]


def test_every_understood_wish_has_its_own_words_and_can_be_taken_off(silent):
    wanted = silent | {"scales": [scale("pacing", 2, 3), scale("politics", 0, 1)], "genres": ["horror"], "not_genres": ["romance"],
                       "tones": ["dark"], "not_tones": ["romantic"], "styles": ["spare"], "not_styles": ["dense"],
                       "humor_styles": ["satirical"], "not_humor_styles": ["dark"], "avoid": ["animal harm"], "worlds": ["our world"],
                       "eras": ["past"], "endings": ["happy"], "audiences": ["adult"], "lengths": ["short"], "subjects": ["history"],
                       "highest_rating": "PG", "short_stories": True, "version": "cleaned"}
    labels = [chip.label for chip in chips.shown(wanted)]
    assert len(labels) == len(set(labels)) == 20
    for chip in chips.shown(wanted):
        wanted, _label = chips.without(wanted, chip.code)
    assert wanted == silent


def test_a_word_that_isnt_there_cant_be_taken_off(silent):
    for code in ("genres:horror", "format:", "nonsense"):
        with pytest.raises(AppError, match="already taken off"):
            chips.without(silent | {"format": "paper"}, code)
