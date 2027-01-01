"""The demo has something to show on every page, and never touches anything of the reader's own."""
import _thread
import json
import re
import tempfile
import threading
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

import jsonschema
import pytest

from epub_recommender import api_keys, cli, config, db, demo, demo_books, home_pages, lookup, profiles, server, wishes
from epub_recommender.common import llm


class Visitor:
    def __init__(self, address):
        self.address = address
        self.token = re.search(r'name="launch-token" content="([^"]+)"', self.get("/"))[1]

    def get(self, path):
        with urllib.request.urlopen(self.address + path, timeout=20) as answer:
            return answer.read().decode()

    def post(self, path, **sent):
        headers = {"Origin": self.address, "X-Launch-Token": self.token, "Content-Type": "application/json"}
        try:
            with urllib.request.urlopen(urllib.request.Request(self.address + path, json.dumps(sent).encode(), headers),
                                        timeout=20) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            return json.load(error)


@pytest.fixture
def visit(monkeypatch, tmp_path, capsys):
    """Run `run.bat demo` in an empty temporary folder, without settings or a key, while `reader` looks around in it."""
    def forbidden(*_args, **_values):
        raise AssertionError("the demo must not use this")

    for module, name in ((config, "load"), (db, "prepare"), (api_keys, "get"), (llm, "connect"), (llm, "ask")):
        monkeypatch.setattr(module, name, forbidden)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    mine = [path for path in (db.DATABASE_PATH, config.CONFIG_PATH, *db.DATABASE_PATH.parent.glob("*.*")) if path.is_file()]
    before = {path: (path.stat().st_mtime_ns, path.stat().st_size) for path in mine}

    def visit(reader, leave=lambda visitor: visitor.post("/exit")):
        problems = []

        def look(url):
            try:
                visitor = Visitor(url.rstrip("/"))
                reader(visitor)
                leave(visitor)
            except BaseException as error:  # noqa: BLE001 (shown by the test itself)
                problems.append(error)
                _thread.interrupt_main()

        monkeypatch.setattr(server.webbrowser, "open", lambda url: threading.Thread(target=look, args=[url]).start())
        assert cli.main(["demo"]) == 0, capsys.readouterr().err
        if problems:
            raise problems[0]
        assert list(tmp_path.iterdir()) == []
        assert {path: (path.stat().st_mtime_ns, path.stat().st_size) for path in mine} == before
    return visit


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo")
    demo.build(folder)
    with closing(db.connect(folder / "demo.db")) as con:
        yield con


def test_every_page_has_something_to_show_and_says_its_a_demo(visit):
    def reader(visitor):
        home = visitor.get("/")
        assert "reading 2 books" in home and home.count("<strong>") and "no unread book of this kind" not in home
        for path, expected in {"/": "The Saltglass Heir", "/tbr": "Mossgate Library", "/wish-list": "Book 3 of The Cinnabar Run",
                               "/missing": "The Cinnabar Run", "/my-reading": "Where it came from: library",
                               "/lookup?q=odalys": "A Subpoena for the Moon",
                               "/lookup?q=saltglass": "The Saltglass Siege", "/books/1": "Your copies", "/books/1/edit": "Reset",
                               "/changes": "Your changes",
                               "/learned": "Too much swearing", "/series/1": "Teahouse", "/authors/1": "Finchmere"}.items():
            page = visitor.get(path)
            assert expected in page and "This is a demo with made-up books" in page
        with urllib.request.urlopen(visitor.address + "/covers/1", timeout=20) as cover:
            assert cover.headers["Content-Type"] == "image/jpeg"
    visit(reader)


def test_every_example_gives_picks_and_other_words_get_an_explanation(visit):
    def reader(visitor):
        for idea in home_pages.IDEAS:
            page = visitor.get(visitor.post("/searches", request=idea)["go"])
            assert page.count('data-status="tbr"') or page.count("Add to TBR") >= 3
        assert "has no AI" in visitor.post("/searches", request="a quiet book about lamps")["error"]
        work = int(re.search(r'href="/books/(\d+)/edit"', page)[1])
        said = visitor.post(f"/searches/{len(home_pages.IDEAS) * 2}/books/{work}/answer", words="too many lamps",
                            codes=["less:emotional_intensity"])
        assert "Not today" in said["message"] and "has no AI" in said["message"]
    visit(reader)


def test_lists_are_saved_in_the_demos_own_folder_and_books_have_no_files(visit):
    def reader(visitor):
        assert "no files" in visitor.post("/books/1/show")["message"]
        assert "saved" in visitor.post("/wish-list/csv").get("message", "").lower()
    visit(reader)


def test_ctrl_c_cleans_up_too(visit):
    visit(lambda _visitor: None, leave=lambda _visitor: _thread.interrupt_main())


def test_an_error_while_starting_leaves_no_folder(monkeypatch, tmp_path, capsys):
    def broken(_folder):
        raise RuntimeError("made up")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(demo, "build", broken)
    assert cli.main(["demo"]) == 1
    assert list(tmp_path.iterdir()) == [] and "The details are in" not in capsys.readouterr().err


@pytest.mark.parametrize("book", demo_books.BOOKS, ids=lambda book: book["title"])
def test_every_profile_passes_the_same_checks_as_a_real_one(book):
    profile = demo.profile_of(book)
    jsonschema.validate(profile, profiles.SCHEMA)
    assert profiles.tidy(profile) == profile
    assert ("none" in profile["humor_style"]) == (profile["scores"]["humor_level"]["value"] == 0)
    assert len(profile["hook"].split()) <= 25


@pytest.mark.parametrize("asked", demo_books.REQUESTS.values(), ids=demo_books.REQUESTS)
def test_every_example_is_understood_the_way_the_ai_would(asked):
    wanted = demo.wishes_of(asked)
    jsonschema.validate(wanted, wishes.SCHEMA)
    assert wishes.tidy(wanted) == wanted


def test_the_examples_are_the_ones_on_home():
    assert tuple(demo_books.REQUESTS) == home_pages.IDEAS


def test_each_book_is_cataloged_once(con):
    assert sorted(row[0] for row in con.execute("SELECT title FROM work")) == sorted(
        book["title"] for book in (*demo_books.BOOKS, demo_books.ELSEWHERE))
    assert len(lookup.current_profiles(con)) == len(demo_books.BOOKS)
    assert Path(con.execute("PRAGMA database_list").fetchone()[2]).name == "demo.db"
