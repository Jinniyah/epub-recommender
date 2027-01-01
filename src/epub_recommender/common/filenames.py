"""Reads author, series, number and title from a standard book name (docs/data-profile.md).

    [<reading order> - ]Last, First — Series #NN — Title
    [<reading order> - ]Last, First — Title

Text is returned as written, apart from Unicode NFC. Making spellings match is a separate step.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

NOT_ALLOWED = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # in a Windows file name
SEPARATOR = re.compile(r"\s+—\s+")
NUMBER = r"\d{1,4}(?:\.\d+)?"
# "AB01 - ", "CD 00 - ", "Short Name 01-03 - ": always ends in a number and comes before the author.
READING_ORDER = re.compile(rf"(?P<code>[^,—]{{0,30}}?)\s?(?P<number>{NUMBER})(?:-{NUMBER})?\s+-\s+(?=[^—]*,)")
SERIES = re.compile(rf"(?P<series>.*\S)\s*#(?:ZZ|(?P<first>{NUMBER})(?:\s*-\s*(?P<last>{NUMBER}))?)", re.IGNORECASE)
# "Title (Series Book 3)", as some store names have it, also with "—Book Three".
WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
SERIES_IN_TITLE = re.compile(rf"(?P<title>.*\S)\s*\((?P<series>[^()]*[^()\s,—-])[\s,—-]+Book\s+#?"
                             rf"(?P<number>{NUMBER}|{'|'.join(WORDS)})\)", re.IGNORECASE)


@dataclass(frozen=True)
class BookName:
    title: str
    author: str | None = None  # "Last, First"; None for the placeholder "Unknown, Unknown"
    series: str | None = None
    number: float | None = None  # None with a series means the position is unknown (#ZZ), never that it's first
    last_number: float | None = None  # only for a range such as #01-03
    order_code: str | None = None  # reading-order prefix: "AB" and 1 for "AB01 - ". It can differ from `number`
    order_number: float | None = None


def parse(name: str) -> BookName | None:
    """Read a file name without its extension, or a book folder's name. None if it isn't a standard name."""
    name = unicodedata.normalize("NFC", name).strip()
    code = order = None
    if prefix := READING_ORDER.match(name):
        code, order = prefix["code"].strip(), float(prefix["number"])
        name = name[prefix.end():]
    author, *rest = SEPARATOR.split(name)
    if not rest or "," not in author or not all(rest):
        return None
    author = None if author.casefold() == "unknown, unknown" else author

    # A series or title can itself contain the separator, so look for the part that ends in #NN.
    title, series, number, last = " — ".join(rest), None, None, None
    for end in range(1, len(rest)):
        if found := SERIES.fullmatch(" — ".join(rest[:end])):
            title, series = " — ".join(rest[end:]), found["series"]
            number, last = _number(found["first"]), _number(found["last"])
            break
    else:
        if found := SERIES_IN_TITLE.fullmatch(title):
            title, series, number = found["title"], found["series"], _number(found["number"])
    return BookName(title, author, series, number, last, code, order)


def reading_order(name: str) -> str:
    """The reading-order prefix as it's written, such as "AB01 - ". Empty if there is none."""
    found = READING_ORDER.match(name)
    return found[0] if found else ""


def write(book: BookName) -> str:
    """The standard name, without a reading order or an extension. What Windows doesn't allow becomes a dash, as in epub-renamer."""
    series = f"{book.series} #{number_text(book.number, book.last_number)} — " if book.series else ""
    return NOT_ALLOWED.sub("—", f"{book.author} — {series}{book.title}").rstrip(" .")


def number_text(first: float | None, last: float | None = None) -> str:
    """Such as "02", "02.5", "01-03", or "ZZ" for a position that isn't known. Never a guess at 01."""
    if first is None:
        return "ZZ"
    return "-".join(f"{whole:02d}" + (f"{part:g}"[1:] if part else "")
                    for whole, part in ((int(n), round(n % 1, 4)) for n in (first, last) if n is not None))


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    return float(WORDS.index(text.lower()) + 1 if text.lower() in WORDS else text)
