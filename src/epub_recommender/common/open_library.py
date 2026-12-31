"""Finds the description of a book in records from Open Library (ADR-011). Their text is untrusted."""
from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable
from typing import Any, NamedTuple

from .authorities import Get
from .normalize import author_key, title_key
from .sanitize import plain_text

NAME = "Open Library"
SEARCH = "https://openlibrary.org/search.json"
FIELDS = "key,title,subtitle,author_name,author_alternative_name,description"
MOST_RECORDS = 20
SHORTEST, LONGEST = 40, 4000  # in letters. Less than a sentence, such as "A novel.", says nothing
ENGLISH = {"the", "and", "to", "with", "for", "from", "his", "her", "their"}  # a text without two of these isn't in English
# After the description, some records list other editions or say where the text comes from.
EXTRAS = re.compile(r"\n\s*[-_*]{3,}|\(?\[source\]|\n\W*(?:also )?contain(?:s|ed in)\b", re.IGNORECASE)
LINK = re.compile(r"\[([^\]]*)\](?:\([^)]*\)|\[\d+\])")


class Record(NamedTuple):
    key: str
    titles: frozenset[str]   # as title keys: with and without the subtitle
    authors: frozenset[str]  # as author keys, other spellings included
    text: str


def search(title: str, last_name: str, get: Get) -> list[Record]:
    answer = json.loads(get(SEARCH, {"title": title, "author": last_name, "fields": FIELDS, "limit": str(MOST_RECORDS)}))
    return [record(item["key"], item["title"], item.get("subtitle"),
                   [*item.get("author_name", []), *item.get("author_alternative_name", [])], item.get("description"))
            for item in answer["docs"]]


def record(key: str, title: str, subtitle: str | None, authors: Iterable[str], description: Any) -> Record:
    titles = {title_key(title), title_key(f"{title}: {subtitle}")} if subtitle else {title_key(title)}
    return Record(key, frozenset(titles), frozenset(map(author_key, authors)), _clean(description))


def best(records: Iterable[Record], title: str, authors: Collection[str]) -> Record | None:
    """The first record with a description, exactly this title and one of these authors, given as author keys."""
    return next((item for item in records if item.text and title_key(title) in item.titles and item.authors & set(authors)), None)


def _clean(description: Any) -> str:
    if isinstance(description, dict):  # the data files have it as {"type": …, "value": …}
        description = description.get("value")
    if not isinstance(description, str):
        return ""
    text = plain_text(LINK.sub(r"\1", EXTRAS.split(description.replace("\r\n", "\n"))[0]).replace("*", ""))
    english = len(ENGLISH & set(text.lower().split())) >= 2
    return text[:LONGEST] if len(text) >= SHORTEST and english else ""
