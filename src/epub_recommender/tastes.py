"""The reader's standing tastes from [preferences], put in terms of book profiles (REC-3).

The words are matched here, on this PC, to the lists that the profiles use. Nothing is sent to an AI.
"""
from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from typing import Literal, NamedTuple

from . import profiles
from .common.filenames import parse
from .common.normalize import title_key
from .config import Preferences
from .lookup import current_profiles
from .names import find_person
from .profiles import Profile

# A word that means a whole family of genres, unless the reader names one of them, such as "cozy fantasy"
FAMILIES = {
    "fantasy": ("epic fantasy", "urban fantasy", "romantasy", "cozy fantasy", "historical fantasy", "fairy tale retelling",
                "sword and sorcery"),
    "science fiction": ("science fiction", "space opera", "military science fiction", "dystopian", "post-apocalyptic"),
    "sci-fi": ("science fiction", "space opera", "military science fiction", "dystopian", "post-apocalyptic"),
    "mystery": ("mystery", "cozy mystery"),
    "suspense": ("thriller", "crime"),
}
# The beginning of a word, and the scale it is about
SCALES = {"politic": "politics", "violen": "violence", "swear": "profanity", "profan": "profanity", "sex": "sexual_content",
          "romance": "romance", "funny": "humor_level", "sad": "emotional_intensity"}
LISTS = {"tone": profiles.TONES, "style": profiles.STYLES, "content_warnings": profiles.WARNINGS}
_NOT_BY_NAME = ("romance", "humor / satire", "other")  # those words say more about a scale
NOTICEABLE = 2  # the level from which a scale counts as "has it"


class Adjustment(NamedTuple):
    """Moves books with one of these traits up or down. Answers about a pick and ratings give these too (REC-15, REC-16)."""
    label: str  # shown to the reader as it is, such as "you like whimsical", or what comes after the `intro`
    traits: tuple[str, ...]  # a scale, such as "violence", or a value in a list, such as "genre:horror"
    wants: Literal["more", "less"]
    strength: float = 1.0
    level: int = NOTICEABLE  # for scales: from here up, a book has the trait
    standing: bool = True  # from before this search, so the request goes first
    only_lowers: bool = False  # "not funny enough" moves the less funny books down, and lifts no other
    intro: str = ""  # such as "you liked other books with". Labels with the same one are told in one sentence


class Tastes(NamedTuple):
    adjustments: list[Adjustment]
    loved: dict[str, Profile]  # by title
    problems: list[str]  # for the reader


def read(con: sqlite3.Connection, preferences: Preferences, known: Mapping[int, Profile] | None = None) -> Tastes:
    adjustments, loved, problems = [], {}, []
    for wants, phrases, words in (("more", preferences.likes, "you like"), ("less", preferences.turn_offs, "you'd rather not have")):
        for phrase in phrases:
            if re.search(r"\b(?:no|not|never|without|less)\b", phrase.casefold()):
                problems.append(f"\"{phrase}\" in your preferences isn't used, because words like \"no\" and \"less\" could "
                                "be read the wrong way round."
                                " Name the thing itself, in likes or in turn_offs.")
            elif traits := traits_in(phrase):
                adjustments.append(Adjustment(f"{words} {phrase}", traits, wants))
            else:
                problems.append(f"The app has no word for \"{phrase}\" in your preferences, so it isn't used.")
    known = current_profiles(con) if known is None else known
    for name, works in find_loved(con, preferences).items():
        described = [work for work in works if work in known]
        if described:
            loved[name] = known[described[0]]
        else:
            problems.append(f"\"{name}\" in loved_books " + ("has no profile yet." if works else "wasn't found."))
    return Tastes(adjustments, loved, problems)


def loved_works(con: sqlite3.Connection, preferences: Preferences) -> set[int]:
    """All the loved books of the settings. They count as read, also if they were never marked."""
    return {work for works in find_loved(con, preferences).values() for work in works}


def find_loved(con: sqlite3.Connection, preferences: Preferences) -> dict[str, list[int]]:
    """The works of each loved book, by the title given. Written like a file name, or just the title."""
    keys = con.execute("SELECT id, title_key FROM work ORDER BY id").fetchall()
    found = {}
    for text in preferences.loved_books:
        name = parse(text)
        title, author = (name.title, name.author) if name else (text, None)
        works = [work for work, key in keys if key == title_key(title)]
        if author:
            person = find_person(con, author)
            by_author = {work for (work,) in con.execute("SELECT work_id FROM work_author WHERE person_id = ?", (person,))}
            works = [work for work in works if work in by_author]
        found[title] = works
    return found


def traits_in(phrase: str) -> tuple[str, ...]:
    """What a phrase such as "dry, sarcastic humor" means in a profile. Empty if none of the words are known."""
    text = phrase.casefold()
    found = [scale for start, scale in SCALES.items() if re.search(rf"\b{start}", text)]
    genres = [genre for genre in profiles.GENRES if genre not in _NOT_BY_NAME and _in(genre, text)]
    for family, members in FAMILIES.items():
        if _in(family, text) and set(genres) <= {family}:
            genres = list(members)
    if _in("satire", text):
        genres.append("humor / satire")
    found += [f"genre:{genre}" for genre in genres]
    if re.search(r"\bhumou?r\b|\bfunny\b", text):  # "dark humor" is a kind of humor, not a dark book
        kinds = [f"humor_style:{style}" for style in profiles.HUMOR_STYLES if style != "none" and _in(style, text)]
        found += kinds or ["humor_level"]
    else:
        found += [f"{field}:{value}" for field, values in LISTS.items() for value in values if _in(value, text)]
    return tuple(dict.fromkeys(found))


def _in(value: str, text: str) -> bool:
    """Whether the text has this value, or one side of it if it's like "dry / sarcastic"."""
    return any(re.search(rf"\b{re.escape(part)}\b", text) for part in value.casefold().split(" / "))


def amount(profile: Profile, trait: str, level: int = NOTICEABLE) -> float:
    """How much a book has of a trait: 1 is fully, 0.5 is only as a second genre."""
    if trait in profile["scores"]:
        return float(profile["scores"][trait]["value"] >= level)
    field, value = trait.split(":", 1)
    if field == "genre":
        return 1.0 if value == profile["genre_primary"] else 0.5 if value in profile["genre_secondary"] else 0.0
    has = profile[field]
    return float(value == has if isinstance(has, str) else value in has)
