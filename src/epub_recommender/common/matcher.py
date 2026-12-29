"""Decides which copies are the same book (ADR-003, ADR-011).

Only an exact key merges. A near match is a suggestion for a person to review, because most are
different books in one series.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import combinations

from rapidfuzz import fuzz

from .normalize import author_key, series_key, title_key

NUMBERS = re.compile(r"\b(?:\d+|[ivx]+|one|two|three|four|five|six|seven|eight|nine|ten)\b")

SUBTITLE_SCORE = 90


@dataclass(frozen=True, order=True)
class BookKey:
    author: str
    title: str


@dataclass(frozen=True)
class Book:
    key: BookKey
    series: str | None = None
    number: float | None = None


@dataclass(frozen=True)
class NearMatch:
    one: BookKey
    other: BookKey
    score: float  # 0 to 100, for sorting the review list


def identify(author: str | None, title: str, series: str | None = None, number: float | None = None,
             aliases: Mapping[str, str] | None = None) -> Book | None:
    """Copies with equal `key`s are the same book. None if the author is unknown: a title alone isn't enough.

    `aliases` maps an author key to the preferred one, for pen names and misspellings.
    """
    if not author:
        return None
    writer = author_key(author)
    return Book(BookKey((aliases or {}).get(writer, writer), title_key(title)),
                series_key(series) if series else None, number)


def near_matches(books: Iterable[Book], threshold: float = 80) -> list[NearMatch]:
    """Pairs by one author whose titles are almost the same, best first."""
    by_author: dict[str, dict[str, list[Book]]] = defaultdict(lambda: defaultdict(list))
    for book in books:
        by_author[book.key.author][book.key.title].append(book)
    found = []
    for titles in by_author.values():
        for one, other in combinations(sorted(titles), 2):
            score = fuzz.token_sort_ratio(one, other)
            if " " in one and other.startswith(one + " "):  # sorted, so `one` is the shorter: a subtitle was added
                score = max(score, SUBTITLE_SCORE)
            if score >= threshold and set(NUMBERS.findall(one)) == set(NUMBERS.findall(other)) \
                    and not _different_places(titles[one], titles[other]):
                found.append(NearMatch(titles[one][0].key, titles[other][0].key, score))
    return sorted(found, key=lambda match: (-match.score, match.one, match.other))


def _different_places(some: list[Book], others: list[Book]) -> bool:
    """True if both are in one series at different known numbers, so they can't be the same book."""
    places, other_places = ({(b.series, b.number) for b in books if b.series and b.number is not None}
                            for books in (some, others))
    shared = {series for series, _ in places} & {series for series, _ in other_places}
    return bool(shared) and not places & other_places
