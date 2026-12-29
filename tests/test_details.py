import io
import time

import pytest
from builders import make_epub
from PIL import Image

from epub_recommender import details, scanner
from epub_recommender.config import Library, Source
from epub_recommender.web import create_app

SOURCE = Source(label="Main", path="Main", type="ebook", role="normal", collection="Kindle")


def picture(color="red", size=(800, 1200)):
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "JPEG")
    return data.getvalue()


@pytest.fixture
def root(tmp_path):
    (tmp_path / "Books" / "Main").mkdir(parents=True)
    return tmp_path / "Books"


@pytest.fixture
def covers(tmp_path):
    return tmp_path / "covers"


@pytest.fixture
def read(con, root, covers):
    def run():
        scanner.scan(con, Library(str(root)), (SOURCE,), now=time.time() + 3600)
        return details.read_all(con, root, covers)
    return run


def book(root, name="Doe, Ann — Harbor", **values):
    return make_epub(root / "Main" / f"{name}.epub", **{"title": "Harbor", "author": "Ann Doe"} | values)


def test_the_blurb_is_sanitized_before_its_stored(con, root, read):
    book(root, description='<p onclick="x()">A <b>calm</b> tale.</p><script>x()</script><img src="http://e.example/a">')
    assert read() == []
    assert tuple(con.execute("SELECT blurb, blurb_source FROM copy").fetchone()) == ("<p>A <b>calm</b> tale.</p>", "file")


def test_the_cover_is_kept_as_a_small_picture(con, root, covers, read):
    book(root, cover=picture())
    read()
    copy = con.execute("SELECT id FROM copy").fetchone()[0]
    with Image.open(covers / f"{copy}.jpg") as image:
        assert image.size == (400, 600)


def test_a_book_is_read_again_only_when_it_changes(con, root, covers, read, monkeypatch):
    path = book(root, cover=picture(), description="Old")
    read()
    opened = []
    real = details.read_book
    monkeypatch.setattr(details, "read_book", lambda path: opened.append(path) or real(path))
    read()
    assert opened == []
    book(root, description="New and longer")
    read()
    assert opened == [path]
    assert con.execute("SELECT blurb FROM copy").fetchone()[0] == "New and longer"
    assert list(covers.iterdir()) == []  # the new version has no cover


def test_a_damaged_book_is_a_problem_every_time_and_doesnt_stop_the_others(con, root, read):
    (root / "Main" / "Doe, Ann — Bad.epub").write_bytes(b"x")
    book(root, description="Fine")
    for _ in range(2):
        assert [problem.path for problem in read()] == [r"Main\Doe, Ann — Bad.epub"]
    assert con.execute("SELECT count(*) FROM copy WHERE blurb = 'Fine'").fetchone()[0] == 1


def test_an_interrupted_run_keeps_what_it_finished(con, root, covers, read, monkeypatch):
    book(root, "Doe, Ann — One", description="One")
    book(root, "Doe, Ann — Two", description="Two")
    monkeypatch.setattr(details, "BATCH", 1)

    def stop(done, total):
        raise KeyboardInterrupt
    scanner.scan(con, Library(str(root)), (SOURCE,), now=time.time() + 3600)
    with pytest.raises(KeyboardInterrupt):
        details.read_all(con, root, covers, stop)
    assert [row[0] for row in con.execute("SELECT blurb FROM copy ORDER BY path")] == ["One", None]
    read()
    assert [row[0] for row in con.execute("SELECT blurb FROM copy ORDER BY path")] == ["One", "Two"]


def test_the_page_shows_a_placeholder_when_a_book_has_no_cover(covers):
    covers.mkdir()
    (covers / "7.jpg").write_bytes(picture())
    client = create_app(5123, "token", on_exit=lambda: None, covers=covers).test_client()
    headers = {"Host": "127.0.0.1:5123"}
    assert client.get("/covers/7", headers=headers).mimetype == "image/jpeg"
    assert client.get("/covers/8", headers=headers).mimetype == "image/svg+xml"
    assert client.get("/covers/..%2f7", headers=headers).status_code == 404
