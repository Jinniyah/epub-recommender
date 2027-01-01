import json

import pytest

from epub_recommender.common import open_library
from epub_recommender.common.open_library import best, record

TEXT = "A lamp maker sails to the empty harbor and finds a letter."


@pytest.fixture
def found():
    return lambda title="Plumwick", subtitle=None, authors=("Ann Doe",), text=TEXT, key="1": record(key, title, subtitle, authors, text)


def test_a_search_sends_the_title_and_last_name_and_reads_the_records():
    sent = []

    def get(url, params):
        sent.append((url, params["title"], params["author"]))
        return json.dumps({"docs": [
            {"key": "/works/1", "title": "Zarrow"},
            {"key": "/works/2", "title": "The Plumwick", "author_name": ["A. Doe"], "author_alternative_name": ["Doe, Ann"],
             "description": TEXT}]})
    records = open_library.search("Plumwick", "Doe", get)
    assert sent == [("https://openlibrary.org/search.json", "Plumwick", "Doe")]
    assert best(records, "Plumwick", {"ann doe"}) == records[1] and records[1].text == TEXT


@pytest.mark.parametrize("other", [{"title": "Plumwick Returns"}, {"title": "Plumwik"}, {"authors": ("Bo Doe",)}, {"authors": ()},
                                   {"text": None}, {"text": "A novel."},
                                   {"text": "Een lampenmaker vaart naar een lege haven en vindt daar een brief."},
                                   {"subtitle": "The Graphic Novel", "title": "Plum"}])
def test_only_the_same_title_by_the_same_author_with_a_real_description_counts(found, other):
    assert best([found(**other)], "Plumwick", {"ann doe"}) is None
    assert best([found(**other), found(key="2")], "Plumwick", {"ann doe"}).key == "2"


def test_the_title_can_include_the_subtitle(found):
    assert best([found(subtitle="A Tale of Lamps")], "Plumwick: A Tale of Lamps", {"ann doe"})


@pytest.mark.parametrize("given", [
    {"type": "/type/text", "value": TEXT},
    f"**{TEXT}**",
    f"<p>{TEXT}</p><script>alert(1)</script>",
    TEXT.replace("harbor", "[harbor](https://example.org/x)"),
    f"{TEXT}\r\n\r\n----------\r\nAlso contained in:\r\n - Zarrow",
    f"{TEXT}\n\nContains:\n - Zarrow",
    f"{TEXT} ([source][1])\n\n[1]: https://example.org"])
def test_a_description_becomes_plain_text_without_extras(found, given):
    assert found(text=given).text == TEXT


def test_a_very_long_description_is_cut(found):
    assert len(found(text="to the harbor " * 5000).text) == open_library.LONGEST
