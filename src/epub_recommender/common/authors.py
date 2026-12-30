"""Splits the author text of a book into single names, each as "Last, First"."""
from __future__ import annotations

import re

JOINED = re.compile(r"\s+(?:and|&)\s+", re.IGNORECASE)
SUFFIX = re.compile(r"(?:jr|sr|ii|iii|iv|md|phd)\.?", re.IGNORECASE)
UNKNOWN = "unknown"


def split_authors(text: str) -> list[str]:
    """'Doe, Ann; Roe, Bo', and co-authors a tool squeezed into one name: 'Doe, Bo Roe & Ann', 'Bo Roe and Ann Doe, Unknown'."""
    names = []
    for part in text.split(";"):
        last, _, first = (piece.strip() for piece in part.partition(","))
        if first.lower() == UNKNOWN:
            first = ""
        if last.lower() == UNKNOWN:
            last, first = first, ""
        if JOINED.search(f"{first} {last}"):
            names += [last_first(name) for name in JOINED.split(f"{first} {last}".strip())]
        else:
            names.append(f"{last}, {first}" if first else last)
    return list(dict.fromkeys(name for name in names if name))


def last_first(name: str) -> str:
    """'Ann B. Doe' as 'Doe, Ann B.'. One word stays as it is."""
    words = name.split()
    end = len(words) - 2 if len(words) > 2 and SUFFIX.fullmatch(words[-1]) else len(words) - 1
    first, last = " ".join(words[:end]), " ".join(words[max(end, 0):])
    return f"{last}, {first}" if first else last
