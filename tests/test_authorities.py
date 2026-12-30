import io
import json
from email.message import Message

import pytest

from epub_recommender.common import authorities
from epub_recommender.common.authorities import Place, Web, ask_isfdb, ask_wikidata


def row(title, author, number=1, kind="NOVEL"):
    return (f'<tr align=left class="table1">\n<td>2001-00-00</td>\n<td>{kind}</td>\n<td>English</td>\n'
            f'<td dir="ltr"><a href="https://isfdb.example/title.cgi?{number}">{title}</a></td>\n'
            f'<td><a href="https://isfdb.example/ea.cgi?7">{author}</a></td>\n</tr>')


def isfdb(*rows, page=""):
    """A `get` that answers a search with these rows, and remembers which title page was opened."""
    def get(url, params):
        if params:
            return "<table>" + "".join(rows) + "</table>"
        get.opened.append(url.rpartition("?")[2])
        return page
    get.opened = []
    return get


SERIES = '<b>Series:</b> <a href="x">Lantern &amp; Lake</a><br><b>Series Number:</b> 2.5<br>'


def test_isfdb_reads_the_number_of_the_right_book():
    get = isfdb(row("Plumwick", "Bo Roe", 1), row("Plumwick", "Ann Doe", 2, kind="INTERVIEW"), row("Zarrow", "Ann Doe", 3),
                row("The Plumwick: A Tale", "Bo Roe</a> <b>and</b> <a>Ann Doe", 4), page=SERIES)
    assert ask_isfdb("Plumwick", "Doe", get) == Place("Lantern & Lake", 2.5)
    assert get.opened == ["4"]


@pytest.mark.parametrize("page,place", [
    ("nothing about a series", Place()),
    ('<b>Series:</b> <a href="x">Lantern</a>', Place("Lantern", None)),
    ('<b>Series Number:</b> 3', Place()),
])
def test_isfdb_without_a_series_or_number(page, place):
    assert ask_isfdb("Plumwick", "Doe", isfdb(row("Lantern: Plumwick", "Ann Doe"), page=page)) == place


def test_isfdb_without_the_book():
    assert ask_isfdb("Plumwick", "Doe", isfdb()) == Place()


def wikidata(*rows):
    def get(url, params):
        get.query = params["query"]
        return json.dumps({"results": {"bindings": [{name: {"value": value} for name, value in row.items()} for row in rows]}})
    return get


def test_wikidata_prefers_an_answer_with_a_number():
    get = wikidata({"itemLabel": "Zarrow", "seriesLabel": "Lantern", "number": "9"}, {"itemLabel": "Plumwick"},
                   {"itemLabel": "Plumwick", "seriesLabel": "Lakes", "number": "first"},
                   {"itemLabel": "Plumwick", "seriesLabel": "Lantern", "number": "2"})
    assert ask_wikidata("Plumwick", "Doe", get) == Place("Lantern", 2)
    assert ask_wikidata("Quillet", "Doe", get) == Place()


def test_a_title_cant_change_the_wikidata_question():
    get = wikidata()
    ask_wikidata('Plum" . } DROP ALL #', "Doe", get)
    assert 'mwapi:search "Plum\\" . } DROP ALL #";' in get.query


def test_requests_are_spaced_and_say_nothing_about_the_reader(monkeypatch):
    waits, requests, clock = [], [], iter([100.0, 100.0, 100.4, 101.0])

    class Answer(io.BytesIO):
        headers = Message()

    def urlopen(request, timeout):
        requests.append(request)
        return Answer("é".encode("latin-1"))
    Answer.headers["Content-Type"] = "text/html; charset=iso-8859-1"
    monkeypatch.setattr(authorities.time, "sleep", waits.append)
    monkeypatch.setattr(authorities.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(authorities.urllib.request, "urlopen", urlopen)
    web = Web()
    assert web.get("https://isfdb.example/se", {"arg": "A & B"}) == "é"
    web.get("https://isfdb.example/title.cgi?4", {})
    assert waits == [0.0, pytest.approx(0.6)]
    assert [request.full_url for request in requests] == [
        "https://isfdb.example/se?arg=A+%26+B", "https://isfdb.example/title.cgi?4"]
    assert requests[0].header_items() == [("User-agent", "personal-library-lookup/1.0")]
