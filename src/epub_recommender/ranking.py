"""Scores how well each book fits a request and the reader, and says why (ADR-007).

No AI and no database: the same input always gives the same order. Nothing here removes a book; that's for the filters.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import NamedTuple

from . import profiles
from .profiles import Profile
from .tastes import Adjustment, amount
from .wishes import IMPORTANCE, UNWANTED, Wishes

VERSION = "5"  # logged with every pick that is shown. Change it whenever a number below changes

SCALE_WISH = dict(zip(IMPORTANCE, (3.0, 2.0, 1.0), strict=True))
GENRE = 3.0  # half for a second genre
OTHER_WISH = 1.5  # one tone, style, kind of humor, setting, ending, length or subject
UNWANTED_WISH = 3.0
AVOID = 7.0  # content the reader asked not to meet: more than the 6 between meeting and missing a main wish
MOST_STANDING = 2.0  # that likes, turn-offs and everything learned together can add or take, so the request leads
SAID, MOST_SAID = 0.5, 1.5  # a reason from an earlier search, for each book that agrees, and the most it can be
RATED, MOST_RATED = 0.25, 1.0  # the same for a trait of books that were rated. That's a guess, so it counts less
HALF_AFTER = 180  # days, after which a reason or a rating counts half
RATINGS = 1.0  # that everything from ratings together can add or take for one book, so it can't drown out what was said
LEAST = 0.05  # anything learned that counts less has faded away, so it isn't named as a reason either
LOVED = 1.0
MOMENTUM = 2.0  # for the next book of a series the reader is in right now. Only when they want to continue one
TBR = 1.5  # for the first book on the TBR list, if it fits everything that was asked for. The less it fits, the less it gets
ON_TBR = "it's on your TBR list"
NAMED = 3  # at most this many labels after one intro, the most important ones
ALIKE = 0.6  # how much a book must be like a loved one to get anything for it

FIELDS = {"tones": "tone", "styles": "style", "humor_styles": "humor_style"}
SINGLE = {"worlds": "world", "eras": "era", "endings": "ending", "lengths": "length"}


Reason = str | tuple[str, str]  # a whole one, or an intro and a label
Points = list[tuple[float, Reason]]


class Pick(NamedTuple):
    work_id: int
    score: float
    why: list[str]  # what counted for it, the most important first
    but: list[str]  # what counted against it
    note: str = ""  # something to know before starting it


def rank(books: Mapping[int, Profile], wishes: Wishes, adjustments: Iterable[Adjustment] = (),
         loved: Mapping[str, Profile] | None = None, recent: Mapping[int, float] | None = None,
         listed: Mapping[int, float] | None = None) -> list[Pick]:
    """Every book, best first. From 0 to 1, `recent` says how lately the reader was in the book's series, and `listed` how high
    it is on the TBR list."""
    adjustments = _that_count(wishes, adjustments)
    picks = [_score(work, profile, wishes, adjustments, loved or {}, (recent or {}).get(work, 0.0), (listed or {}).get(work, 0.0))
             for work, profile in books.items()]
    return sorted(picks, key=lambda pick: (-pick.score, pick.work_id))


def disliked(books: Mapping[int, Profile], wishes: Wishes, adjustments: Iterable[Adjustment]) -> set[int]:
    """The books with something the reader would rather not have, unless the request asks for that very thing."""
    turn_offs = [item for item in _that_count(wishes, adjustments) if item.wants == "less" or item.only_lowers]
    return {work for work, profile in books.items() if _total(_adjusted(profile, turn_offs)) < 0}


def _that_count(wishes: Wishes, adjustments: Iterable[Adjustment]) -> list[Adjustment]:
    asked = _asked(wishes)
    return [item for item in adjustments if not (item.standing and asked & set(item.traits))]


def _score(work: int, profile: Profile, wishes: Wishes, adjustments: list[Adjustment],
           loved: Mapping[str, Profile], recent: float, listed: float) -> Pick:
    request = _request(profile, wishes) + _adjusted(profile, [item for item in adjustments if not item.standing])
    standing = _adjusted(profile, [item for item in adjustments if item.standing])
    others = _loved(profile, loved)
    if recent:
        others.append((MOMENTUM * recent, "goes on with a series you've been reading"))
    if boost := TBR * listed * _fit(request, wishes):
        others.append((boost, ON_TBR))
    score = _total(request) + max(-MOST_STANDING, min(MOST_STANDING, _total(standing))) + _total(others)
    if score > 0:  # an unsure profile only ever lowers a book
        score *= 0.5 + 0.5 * profile["confidence"]
    # Only what was really counted, so the reasons are honest
    reasons = sorted(request + standing + others, key=lambda item: -abs(item[0]))
    return Pick(work, score, _told(reason for points, reason in reasons if points > 0),
                _told(reason for points, reason in reasons if points < 0))


def _told(reasons: Iterable[Reason]) -> list[str]:
    """Each reason once, and those with the same intro as one: "you liked other books with politics and romance"."""
    found: dict[str, list[str]] = {}
    for reason in reasons:
        intro, label = (reason, "") if isinstance(reason, str) else reason
        labels = found.setdefault(intro, [])
        if label not in labels:
            labels.append(label)
    return [f"{intro} {_listed(labels[:NAMED])}".strip() for intro, labels in found.items()]


def _listed(labels: list[str]) -> str:
    return " and ".join([", ".join(labels[:-1]), labels[-1]] if len(labels) > 1 else labels)


def _fit(request: Points, wishes: Wishes) -> float:
    """From 0 to 1: how much of what was asked for a book has, so the TBR list can't lift one that doesn't fit."""
    wanted = [GENRE] * bool(wishes["genres"]) + [SCALE_WISH[wish["importance"]] for wish in wishes["scales"]]
    wanted += [OTHER_WISH] * (sum(len(wishes[name]) for name in FIELDS) + sum(bool(wishes[name]) for name in (*SINGLE, "subjects")))
    total = _total(request)
    return max(0.0, total) / sum(wanted) if wanted else float(total >= 0)


def _total(points: Points) -> float:
    return sum(number for number, _reason in points)


def _adjusted(profile: Profile, adjustments: Iterable[Adjustment]) -> Points:
    points = []
    for item in adjustments:
        has = max(amount(profile, trait, item.level) for trait in item.traits)
        reason = (item.intro, item.label) if item.intro else item.label
        if item.wants == "less":
            points.append((-item.strength * has, reason))
        else:
            points.append((-item.strength * (1 - has) if item.only_lowers else item.strength * has, reason))
    return points


def _loved(profile: Profile, loved: Mapping[str, Profile]) -> Points:
    """For the one loved book it is most like, so a long list doesn't count for more."""
    likeness, title = max(((_alike(profile, other), title) for title, other in loved.items()), default=(0.0, ""))
    return [(LOVED * (likeness - ALIKE) / (1 - ALIKE), f"like {title}, which you love")] if likeness > ALIKE else []


def _request(profile: Profile, wishes: Wishes) -> Points:
    points = [*_genres(profile, wishes["genres"])]
    for wish in wishes["scales"]:
        level = profile["scores"][wish["scale"]]["value"]
        off = max(wish["lowest"] - level, level - wish["highest"], 0)  # one level off counts nothing, more counts against
        points.append((SCALE_WISH[wish["importance"]] * max(1 - off, -1), profiles.level_text(wish["scale"], level)))
    for wanted, name in FIELDS.items():
        points += [(OTHER_WISH, _named(name, value)) for value in wishes[wanted] if value in profile[name]]
        points += [(-UNWANTED_WISH, _named(name, value)) for value in wishes[UNWANTED[wanted]] if value in profile[name]]
    points += [(-UNWANTED_WISH * amount(profile, f"genre:{genre}"), genre) for genre in wishes["not_genres"]]
    points += [(-AVOID, f"has {warning}") for warning in wishes["avoid"] if warning in profile["content_warnings"]]
    for wanted, name in SINGLE.items():
        if wishes[wanted] and profile[name] != "unknown":
            points.append((OTHER_WISH if profile[name] in wishes[wanted] else -OTHER_WISH, _named(name, profile[name])))
    if wishes["subjects"]:
        subject = profile["nonfiction"]["subject"]
        points.append((OTHER_WISH, f"about {subject}") if subject in wishes["subjects"]
                      else (-OTHER_WISH, "fiction" if subject == "not nonfiction" else f"about {subject}"))
    return points


def _genres(profile: Profile, wanted: list[str]) -> Points:
    """A book of another genre stays in, lower and labeled as a near miss."""
    genre = profile["genre_primary"]
    if not wanted:
        return []
    if genre in wanted:
        return [(GENRE, genre)]
    if second := [other for other in profile["genre_secondary"] if other in wanted]:
        return [(GENRE / 2, f"near miss: {genre} with {second[0]}")]
    return [(-GENRE / 2, f"near miss: {genre}")]


def _named(name: str, value: str) -> str:
    return {"humor_style": f"{value} humor", "ending": f"ending: {value}", "length": f"length: {value}",
            "world": f"set in {value}", "era": f"set in the {value}"}.get(name, value)


def _asked(wishes: Wishes) -> set[str]:
    """The traits that the request itself speaks about. There, it goes before the standing tastes."""
    asked = {wish["scale"] for wish in wishes["scales"]}
    asked |= {f"genre:{genre}" for genre in wishes["genres"] + wishes["not_genres"]}
    asked |= {f"content_warnings:{warning}" for warning in wishes["avoid"]}
    asked |= {f"length:{length}" for length in wishes["lengths"]} | {f"audience:{audience}" for audience in wishes["audiences"]}
    return asked | {f"{name}:{value}" for wanted, name in FIELDS.items() for value in wishes[wanted] + wishes[UNWANTED[wanted]]}


def _alike(one: Profile, other: Profile) -> float:
    """From 0 to 1: genre, tone, kind of humor and scales count the same."""
    def shared(first: Iterable[str], second: Iterable[str]) -> float:
        first, second = set(first), set(second)
        return len(first & second) / len(first | second) if first | second else 1.0
    steps = [abs(one["scores"][scale]["value"] - other["scores"][scale]["value"]) for scale in profiles.SCALES]
    return (shared([one["genre_primary"], *one["genre_secondary"]], [other["genre_primary"], *other["genre_secondary"]])
            + shared(one["tone"], other["tone"]) + shared(one["humor_style"], other["humor_style"])
            + 1 - sum(steps) / (3 * len(steps))) / 4
