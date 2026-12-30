"""Asks ISFDB and Wikidata which number a book has in its series (ADR-011).

Only a title and an author's last name are sent. Answers are untrusted text and are never used without a person's yes.
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from typing import NamedTuple

from rapidfuzz import fuzz

from .normalize import author_key, title_key

HEADERS = {"User-Agent": "personal-library-lookup/1.0"}  # nothing about the reader
SECONDS_BETWEEN_REQUESTS = 1.0
TIMEOUT = 30
MAX_BYTES = 5_000_000
SAME_TITLE = 90

Get = Callable[[str, Mapping[str, str]], str]


class Place(NamedTuple):
    series: str | None = None
    number: float | None = None


class Web:
    """Gets pages from one service, at most one a second. Raises OSError if that fails."""

    def __init__(self) -> None:
        self._last = float("-inf")

    def get(self, url: str, params: Mapping[str, str]) -> str:
        time.sleep(max(0.0, self._last + SECONDS_BETWEEN_REQUESTS - time.monotonic()))
        self._last = time.monotonic()
        address = f"{url}?{urllib.parse.urlencode(params)}" if params else url
        request = urllib.request.Request(address, headers=HEADERS)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            return answer.read(MAX_BYTES).decode(answer.headers.get_content_charset() or "utf-8", errors="replace")


# ---- ISFDB: science fiction and fantasy. It has no search API, so this reads its pages

ISFDB_SEARCH = "https://www.isfdb.org/cgi-bin/se.cgi"
ISFDB_TITLE = "https://www.isfdb.org/cgi-bin/title.cgi"
BOOK_TYPES = {"NOVEL", "COLLECTION", "ANTHOLOGY", "OMNIBUS", "CHAPBOOK", "SHORTFICTION"}
ROW = re.compile(r"<tr align=left class=\"table\d\">(.*?)</tr>", re.DOTALL)
CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.DOTALL)
TAG = re.compile(r"<[^>]*>")
TITLE_ID = re.compile(r"title\.cgi\?(\d+)")
SERIES = re.compile(r"<b>Series:</b>\s*<a[^>]*>(.*?)</a>", re.DOTALL)
NUMBER = re.compile(r"<b>Series Number:</b>\s*(\d+(?:\.\d+)?)")


def ask_isfdb(title: str, last_name: str, get: Get) -> Place:
    for row in ROW.findall(get(ISFDB_SEARCH, {"arg": title, "type": "Fiction Titles"})):
        cells = CELL.findall(row)
        if len(cells) < 5 or _text(cells[1]) not in BOOK_TYPES or not (number := TITLE_ID.search(cells[3])):
            continue
        if _same_title(title, _text(cells[3])) and _has_name(_text(cells[4]), last_name):
            page = get(f"{ISFDB_TITLE}?{number[1]}", {})
            series, place = SERIES.search(page), NUMBER.search(page)
            return Place(_text(series[1]) if series else None, float(place[1]) if series and place else None)
    return Place()


# ---- Wikidata: any kind of book

WIKIDATA = "https://query.wikidata.org/sparql"
QUERY = """SELECT ?itemLabel ?seriesLabel ?number WHERE {
  SERVICE wikibase:mwapi {
    bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch";
                    mwapi:search %s; mwapi:language "en".
    ?item wikibase:apiOutputItem mwapi:item. }
  ?item wdt:P50 ?author. ?author rdfs:label ?name.
  FILTER(LANG(?name) = "en" && CONTAINS(LCASE(?name), LCASE(%s)))
  OPTIONAL { ?item p:P179 ?part. ?part ps:P179 ?series. OPTIONAL { ?part pq:P1545 ?number } }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} LIMIT 20"""


def ask_wikidata(title: str, last_name: str, get: Get) -> Place:
    query = QUERY % (json.dumps(title), json.dumps(last_name))  # quoted, so a title can't change the question
    rows = json.loads(get(WIKIDATA, {"query": query, "format": "json"}))["results"]["bindings"]
    places = []
    for row in rows:
        book, series, number = (row.get(name, {}).get("value") for name in ("itemLabel", "seriesLabel", "number"))
        if book and series and _same_title(title, book):
            places.append(Place(series, float(number) if number and re.fullmatch(r"\d+(\.\d+)?", number) else None))
    return max(places, key=lambda place: place.number is not None, default=Place())


SERVICES: dict[str, Callable[[str, str, Get], Place]] = {"ISFDB": ask_isfdb, "Wikidata": ask_wikidata}


def _text(markup: str) -> str:
    return " ".join(html.unescape(TAG.sub("", markup)).split())


def _same_title(ours: str, theirs: str) -> bool:
    names = (theirs, *theirs.split(": "))  # "Series: Title" and "Title: Subtitle" are common
    return any(fuzz.token_sort_ratio(title_key(ours), title_key(name)) >= SAME_TITLE for name in names)


def _has_name(names: str, last_name: str) -> bool:
    return set(author_key(last_name).split()) <= set(author_key(names.replace(",", " ")).split())
