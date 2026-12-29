"""Turns names into matching keys, so different spellings of the same thing compare equal (FR135).

Keys are only for matching. Never show them, and never use them to rename a file.
Pen names and real misspellings aren't handled here: those belong in the alias lists (ADR-004).
"""
from __future__ import annotations

import re
import unicodedata

ARTICLE = re.compile(r"^(?:the|an?) (?=.)")
SERIES_WORD = re.compile(r"(?<=.) (?:series|saga|novels|trilogy|chronicles)$")
AUTHOR_SUFFIXES = {"jr", "sr"}
# Added by stores, not part of the title. Anything else in brackets may matter, such as "(Volume 2)".
CLUTTER = re.compile(
    r"\s*[\[(](?:dramatized adaptation|unabridged|abridged|kindle edition|a novel|daw book collectors|tor fantasy"
    r"|signet classics|apple paperbacks|yearling newbery)[\])]|\s*[:—-]\s*a novel$", re.IGNORECASE)


def title_key(title: str) -> str:
    return ARTICLE.sub("", _fold(CLUTTER.sub("", title)) or _fold(title))


def series_key(series: str) -> str:
    return SERIES_WORD.sub("", ARTICLE.sub("", _fold(series)))


def author_key(author: str) -> str:
    """The same for 'Last, First' and 'First Last', and for 'A. B.', 'A.B.' and 'AB'."""
    words, initials = [], ""
    for word in [*_fold(author).split(), ""]:
        if len(word) == 1:
            initials += word
            continue
        words += [initials, word]
        initials = ""
    return " ".join(sorted(word for word in words if word and word not in AUTHOR_SUFFIXES))


def _fold(text: str) -> str:
    """Lowercase words separated by single spaces, without accents or punctuation."""
    text = unicodedata.normalize("NFKD", text).casefold().replace("&", " and ")
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"['‘’‛ʼ`´]", "", text)  # "Night's" is one word, whichever apostrophe it has
    return " ".join(re.sub(r"[\W_]+", " ", text).split()) or text.strip()  # keep a title that's only punctuation
