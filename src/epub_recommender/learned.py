"""What the reader said and rated before, as adjustments for the next search (ADR-007).

Worked out again for every search and never stored, so an undone answer, a corrected score or a changed rating is right by
itself. Nothing here is ever sent to an AI.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from datetime import date

from . import answers, history, profiles
from .answers import Reason
from .names import find_person, natural
from .profiles import Profile
from .ranking import HALF_AFTER, LEAST, MOST_RATED, MOST_SAID, RATED, SAID
from .tastes import NOTICEABLE, Adjustment

LIKED, NOT_LIKED = 4, 2  # stars: this many or more, and this many or less. Anything between teaches nothing
AGREE = 2  # books, before a rating says something about a trait

SCALES = {  # what a book with a lot of it has
    "pacing": "a fast pace", "characterization": "rich characters", "humor_level": "lots of humor", "politics": "politics",
    "reading_weight": "a demanding read", "profanity": "swearing", "violence": "violence", "sexual_content": "explicit scenes",
    "romance": "romance", "emotional_intensity": "strong emotions"}
LISTS = {"tone": "{} tone", "style": "{} style", "humor_style": "{} humor", "length": "{} length", "audience": "for {} readers"}


def adjustments(con: sqlite3.Connection, search: int, today: date, known: Mapping[int, Profile]) -> list[Adjustment]:
    """From all `known` profiles, for this search, without what was said in it: that counts on its own, and more."""
    return [*_from_reasons(con, search, today), *_from_ratings(con, today, known)]


def _from_reasons(con: sqlite3.Connection, search: int, today: date) -> Iterator[Adjustment]:
    rows = con.execute("""SELECT work_id, trait, wants, level, search_id, date(created_at) AS day
                          FROM feedback_reason r JOIN feedback f ON f.id = feedback_id
                          WHERE undone_at IS NULL AND carry_forward AND removed_at IS NULL ORDER BY r.id""")
    newest = {(row["work_id"], row["trait"], row["wants"]): row for row in rows}
    groups = defaultdict(list)
    for row in newest.values():
        if row["search_id"] != search:
            # "Too long" is one thing to say, whether the book was long or even longer
            groups["length" if row["trait"].startswith("length:") else row["trait"]].append(row)
    for group in groups.values():
        less, more = (sum(_weight(row["day"], today) for row in group if row["wants"] == wants) for wants in ("less", "more"))
        strength = min(MOST_SAID, SAID * abs(less - more))
        if strength >= LEAST:
            wants = "less" if less > more else "more"
            reason = _widest([Reason(_renamed(con, row["trait"]), wants, row["level"]) for row in group if row["wants"] == wants])
            yield answers.adjustment(reason, strength, standing=True)._replace(label=f"you've said before: {_said(reason)}")


def _from_ratings(con: sqlite3.Connection, today: date, known: Mapping[int, Profile]) -> Iterator[Adjustment]:
    """A trait that more than half of the books have says nothing about why one was liked."""
    rated = {row["work_id"]: row for row in con.execute("""SELECT work_id, rating, coalesce(date, date(created_at)) AS day
                                                           FROM reading_event WHERE rating IS NOT NULL ORDER BY id""")}
    opinions = {work: (row["rating"] >= LIKED, _weight(row["day"], today)) for work, row in rated.items()
                if row["rating"] >= LIKED or row["rating"] <= NOT_LIKED}
    if len(opinions) < AGREE:
        return
    has = {work: _traits(profile) for work, profile in answers.with_authors(con, known).items()}
    common = Counter(trait for traits in has.values() for trait in traits)
    weights: dict[str, dict[bool, list[float]]] = defaultdict(lambda: {True: [], False: []})
    for work, (liked, weight) in opinions.items():
        for trait in has.get(work, ()):
            weights[trait][liked].append(weight)
    for trait, by in sorted(weights.items()):
        liked = sum(by[True]) > sum(by[False])
        strength = min(MOST_RATED, RATED * abs(sum(by[True]) - sum(by[False])))
        if len(by[liked]) < AGREE or strength < LEAST or 2 * common[trait] > len(has):
            continue
        if liked and trait.startswith("content_warnings:"):  # a book is liked in spite of those
            continue
        label = f"you {'liked' if liked else 'disliked'} other books with this: {_named(trait)}"
        yield Adjustment(label, (trait,), "more" if liked else "less", strength)


def _widest(reasons: list[Reason]) -> Reason:
    """All are about the same thing. The one that counts for the most books, as in an open search."""
    if reasons[0].trait.startswith("length:"):
        return min(reasons, key=lambda reason: profiles.LENGTHS.index(reason.trait.removeprefix("length:")))
    return (min if reasons[0].wants == "less" else max)(reasons, key=lambda reason: reason.level or 0)


def _weight(day: str, today: date) -> float:
    return 0.5 ** (max(0, (today - history.about(day)).days) / HALF_AFTER)


def _traits(profile: Profile) -> set[str]:
    """Everything a reason can be about too."""
    traits = {scale for scale in SCALES if profile["scores"][scale]["value"] >= NOTICEABLE}
    traits |= {f"genre:{genre}" for genre in (profile["genre_primary"], *profile["genre_secondary"])}
    traits |= {f"{field}:{value}" for field in (*answers.LISTS, "author") for value in profile[field] if value != "none"}
    return traits | {f"{field}:{profile[field]}" for field in ("length", "audience")}


def _named(trait: str) -> str:
    if trait in SCALES:
        return SCALES[trait]
    field, value = trait.split(":", 1)
    return f"written by {natural(value)}" if field == "author" else LISTS.get(field, "{}").format(value)


def _said(reason: Reason) -> str:
    return f"not this author: {natural(reason.trait.removeprefix('author:'))}" if reason.trait.startswith("author:") else reason.label


def _renamed(con: sqlite3.Connection, trait: str) -> str:
    """The author's name as it is now, if it was changed since."""
    if not trait.startswith("author:"):
        return trait
    person = find_person(con, trait.removeprefix("author:"))
    row = con.execute("SELECT name FROM person WHERE id = ?", (person,)).fetchone()
    return f"author:{row['name']}" if row else trait
