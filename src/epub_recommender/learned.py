"""What the reader said and rated before, as adjustments for the next search (ADR-007).

Worked out again for every search and never stored, so an undone answer, a corrected score or a changed rating is right by
itself. Nothing here is ever sent to an AI.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from datetime import date
from typing import NamedTuple

from . import answers, history, profiles
from .answers import Reason
from .config import Preferences
from .errors import AppError
from .names import find_person, natural
from .profiles import Profile
from .ranking import HALF_AFTER, LEAST, MOST_RATED, MOST_SAID, RATED, RATINGS, SAID
from .tastes import NOTICEABLE, Adjustment, amount

LIKED, NOT_LIKED = 4, 2  # stars: this many or more, and this many or less. Anything between teaches nothing
AGREE = 2  # books, before a rating says something about a trait
MEDIUM, STRONG = 0.75, 1.25  # from which strength a line is called that. One new reason is mild, two are medium

SCALES = {  # what a book with a lot of it has
    "pacing": "a fast pace", "characterization": "rich characters", "humor_level": "lots of humor", "politics": "politics",
    "reading_weight": "a demanding read", "profanity": "swearing", "violence": "violence", "sexual_content": "explicit scenes",
    "romance": "romance", "emotional_intensity": "strong emotions"}
LISTS = {"tone": "{} {} tone", "style": "{} {} style", "humor_style": "{} humor", "length": "{} {} length",
         "audience": "{} readers", "genre": "the genre {}"}


class Source(NamedTuple):
    """A book that something was learned from."""
    work: int
    day: str  # when it was said, or finished. As exact as we know
    reason: int = 0  # the ID in feedback_reason. 0: it was a rating
    stars: float = 0


class Line(NamedTuple):
    """One thing that was learned."""
    name: str  # such as "too violent", or "you liked books with romance"
    adjustment: Adjustment
    books: list[Source]  # that agree, the newest first
    against: int = 0  # how many books say the opposite, so it counts less

    @property
    def strength(self) -> str:
        return "mild" if self.adjustment.strength < MEDIUM else "medium" if self.adjustment.strength < STRONG else "strong"


def adjustments(con: sqlite3.Connection, search: int, today: date, known: Mapping[int, Profile]) -> list[Adjustment]:
    """For this search, without what was said in it: that counts on its own, and more."""
    return [line.adjustment for line in (*from_reasons(con, today, search), *from_ratings(con, today, known))]


def from_reasons(con: sqlite3.Connection, today: date, search: int = 0) -> Iterator[Line]:
    """Without the reasons of this `search`.

    Why the reader gave up on a book counts only as long as that is in its history, so "Not read" takes the reason along.
    """
    rows = con.execute("""SELECT r.id, work_id, trait, wants, level, search_id, date(created_at) AS day
                          FROM feedback_reason r JOIN feedback f ON f.id = feedback_id
                          WHERE undone_at IS NULL AND carry_forward AND removed_at IS NULL
                            AND (outcome <> 'never' OR EXISTS (SELECT 1 FROM reading_event e
                                                               WHERE e.work_id = f.work_id AND e.kind = 'didnt_finish'))
                          ORDER BY r.id""")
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
            agree = [row for row in group if row["wants"] == wants]
            reason = _widest([Reason(_renamed(con, row["trait"]), wants, row["level"]) for row in agree])
            adjustment = answers.adjustment(reason, strength, standing=True)._replace(label=_said(reason), intro="you've said before:")
            yield Line(_said(reason), adjustment, _newest([Source(row["work_id"], row["day"], row["id"]) for row in agree]),
                       len(group) - len(agree))


def from_ratings(con: sqlite3.Connection, today: date, known: Mapping[int, Profile]) -> list[Line]:
    """From all `known` profiles. A trait that more than half of the books have says nothing about why one was liked."""
    rated = {row["work_id"]: row for row in con.execute("""SELECT work_id, rating, coalesce(date, date(created_at)) AS day
                                                           FROM reading_event WHERE rating IS NOT NULL ORDER BY id""")}
    opinions = [Source(work, row["day"], stars=row["rating"]) for work, row in rated.items()
                if row["rating"] >= LIKED or row["rating"] <= NOT_LIKED]
    if len(opinions) < AGREE:
        return []
    described = answers.with_authors(con, known)
    has = {work: _traits(profile) for work, profile in described.items()}
    common = Counter(trait for traits in has.values() for trait in traits)
    books: dict[str, dict[bool, list[Source]]] = defaultdict(lambda: {True: [], False: []})
    for book in opinions:
        for trait in has.get(book.work, ()):
            books[trait][book.stars >= LIKED].append(book)
    found = {}
    for trait, by in sorted(books.items()):
        net = sum(_weight(book.day, today) for book in by[True]) - sum(_weight(book.day, today) for book in by[False])
        liked, strength = net > 0, min(MOST_RATED, RATED * abs(net))
        if len(by[liked]) < AGREE or strength < LEAST or 2 * common[trait] > len(has):
            continue
        if liked and trait.startswith("content_warnings:"):  # a book is liked in spite of those
            continue
        opinion = f"you {'liked' if liked else 'disliked'}"
        adjustment = Adjustment(_named(trait), (trait,), "more" if liked else "less", strength, intro=f"{opinion} other books with")
        found[trait] = Line(f"{opinion} books with {_named(trait)}", adjustment, _newest(by[liked]), len(by[not liked]))
    # A book has many traits. Made smaller together, they keep their differences and leave room for what was said
    signed = {trait: line.adjustment.strength * (1 if line.adjustment.wants == "more" else -1) for trait, line in found.items()}
    highest = max((abs(sum(signed[trait] * amount(profile, trait) for trait in signed.keys() & has[work]))
                   for work, profile in described.items()), default=0.0)
    smaller = max(1.0, highest / RATINGS)
    return [line._replace(adjustment=line.adjustment._replace(strength=line.adjustment.strength / smaller)) for line in found.values()]


def forget(con: sqlite3.Connection, reasons: Collection[int]) -> list[int]:
    """These don't count for later searches any more. Returns what was forgotten, for `remember`.

    With every older answer that said the same about the same book, or that one would count again.
    """
    found = []
    for reason in reasons:
        found += [number for (number,) in con.execute("""
            SELECT r.id FROM feedback_reason r JOIN feedback f ON f.id = r.feedback_id
            JOIN feedback_reason one ON one.trait = r.trait AND one.wants = r.wants
            JOIN feedback g ON g.id = one.feedback_id AND g.work_id = f.work_id
            WHERE one.id = ? AND r.removed_at IS NULL AND f.undone_at IS NULL AND f.carry_forward""", (reason,))]
    if not found:
        raise AppError("That was already forgotten.")
    with con:
        con.executemany("UPDATE feedback_reason SET removed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                        [(number,) for number in found])
    return found


def remember(con: sqlite3.Connection, reasons: Collection[int]) -> None:
    with con:
        con.executemany("UPDATE feedback_reason SET removed_at = NULL WHERE id = ?", [(number,) for number in reasons])


def strongest(lines: Iterable[Line]) -> list[Line]:
    return sorted(lines, key=lambda line: (-line.adjustment.strength, line.name))


def told(con: sqlite3.Connection, today: date, known: Mapping[int, Profile], preferences: Preferences, file: str) -> list[str]:
    """Everything that counts besides the request, for the command line."""
    titles = dict(con.execute("SELECT id, title FROM work").fetchall())
    texts = []
    for heading, lines in (("What you said:", from_reasons(con, today)),
                           ("What the app worked out from your ratings:", from_ratings(con, today, known))):
        texts.append(heading)
        before = len(texts)
        for line in strongest(lines):
            texts.append(f"  {line.name} ({line.strength})")
            texts += [f"      {titles[book.work]}, {book.day}" + (f", {book.stars:g} stars" if book.stars else "") for book in line.books]
            texts += [(f"      {line.against} of your books {'says' if line.against == 1 else 'say'} the opposite,"
                       " so this counts less")] * bool(line.against)
        texts += ["  Nothing yet."] * (len(texts) == before)
    texts.append(f"From your settings, in {file}:")
    for name, values in (("Likes", preferences.likes), ("Turn-offs", preferences.turn_offs), ("Loved books", preferences.loved_books)):
        texts.append(f"  {name}: {', '.join(values) or 'none'}")
    return texts


def _newest(books: list[Source]) -> list[Source]:
    return sorted(books, key=lambda book: history.about(book.day), reverse=True)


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
    if field == "author":
        return f"{natural(value)} as the author"
    words = LISTS.get(field, "{}")
    return words.format("an" if value[0] in "aeio" else "a", value) if words.startswith("{} {}") else words.format(value)


def _said(reason: Reason) -> str:
    return f"not this author: {natural(reason.trait.removeprefix('author:'))}" if reason.trait.startswith("author:") else reason.label


def _renamed(con: sqlite3.Connection, trait: str) -> str:
    """The author's name as it is now, if it was changed since."""
    if not trait.startswith("author:"):
        return trait
    person = find_person(con, trait.removeprefix("author:"))
    row = con.execute("SELECT name FROM person WHERE id = ?", (person,)).fetchone()
    return f"author:{row['name']}" if row else trait
