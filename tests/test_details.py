import io
import time
from dataclasses import replace

import pytest
from builders import make_audio_folder, make_epub
from PIL import Image

from epub_recommender import details, scanner
from epub_recommender.config import Library, Source
from epub_recommender.web import create_app

SOURCE = Source(label="Main", path="Main", type="ebook", role="normal", collection="Kindle")
AUDIO = Source(label="Audio", path="Audio", type="audiobook", role="audiobook", layout="folder_per_book",
               collection="Chirp")


def picture(color="red", size=(800, 1200)):
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "JPEG")
    return data.getvalue()


@pytest.fixture
def root(tmp_path):
    (tmp_path / "Books" / "Main").mkdir(parents=True)
    (tmp_path / "Books" / "Audio").mkdir()
    return tmp_path / "Books"


@pytest.fixture
def covers(tmp_path):
    return tmp_path / "covers"


@pytest.fixture
def read(con, root, covers):
    def run(audio=AUDIO, **options):
        files = scanner.scan(con, Library(str(root)), (SOURCE, audio), now=time.time() + 3600).files
        return details.read_all(con, files, covers, **options)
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
    with pytest.raises(KeyboardInterrupt):
        read(progress=stop)
    assert [row[0] for row in con.execute("SELECT blurb FROM copy ORDER BY path")] == ["One", None]
    read()
    assert [row[0] for row in con.execute("SELECT blurb FROM copy ORDER BY path")] == ["One", "Two"]


def audiobook(root, **values):
    return make_audio_folder(root / "Audio" / "Doe, Ann — Harbor", **{"title": "Harbor", "author": "Ann Doe"} | values)


def test_an_audiobook_has_chapters_length_and_cover(con, root, covers, read):
    audiobook(root, chapters=5, frames=2297, cover=picture())
    assert read() == []
    row = con.execute("SELECT * FROM copy").fetchone()
    assert (row["chapters"], row["minutes"], row["details_stamp"]) == (5, 5, row["file_stamp"])
    assert (covers / f"{row['id']}.jpg").is_file()


@pytest.mark.parametrize("tags,narrator", [
    ({"TPE2": "Ann Doe", "TCOM": "Narrated by Bo Roe & Cy Poe"}, "Bo Roe & Cy Poe"),
    ({"TPE2": "Read by: Bo Roe"}, "Bo Roe"),
    ({"TPE2": "Bo Roe"}, "Bo Roe"),
    ({"TPE2": "Doe, Ann", "TCOM": "Ann Doe"}, None),
    ({}, None),
])
def test_the_narrator_is_never_the_author(con, root, read, tags, narrator):
    audiobook(root, extra=tags)
    read()
    row = con.execute("SELECT * FROM copy").fetchone()
    assert (row["narrator"], row["narrator_source"]) == (narrator, "file" if narrator else None)


def test_a_corrected_blurb_is_kept_when_the_file_changes(con, root, read):
    book(root, description="Old")
    read()
    con.execute("UPDATE copy SET blurb = 'Mine', blurb_source = 'manual'")
    book(root, description="New and longer")
    assert read() == []
    row = con.execute("SELECT * FROM copy").fetchone()
    assert (row["blurb"], row["blurb_source"], row["details_stamp"]) == ("Mine", "manual", row["file_stamp"])


def test_skipped_files_and_folders_arent_part_of_an_audiobook(con, root, read):
    folder = audiobook(root, chapters=3)
    make_audio_folder(folder / "Originals", title="t", author="a")
    (folder / "04_corrupted.mp3").write_bytes(b"x")
    audio = replace(AUDIO, skip_dirs=("Originals",), skip_name_patterns=("*_corrupted*",))
    assert read(audio) == []
    assert con.execute("SELECT chapters FROM copy").fetchone()[0] == 3


def test_a_corrected_narrator_is_kept(con, root, read):
    audiobook(root, extra={"TPE2": "Bo Roe"})
    read()
    con.execute("UPDATE copy SET narrator = 'Mine', narrator_source = 'manual', details_stamp = NULL")
    read()
    assert con.execute("SELECT narrator FROM copy").fetchone()[0] == "Mine"


@pytest.mark.parametrize("content", [b"<?xml version='1.0'?><Error/>", b"not audio" * 500])
def test_one_damaged_chapter_is_reported_by_name(root, read, content):
    folder = audiobook(root, chapters=9)
    (folder / "09 - Chapter 9.mp3").write_bytes(content)
    problems = read()
    assert [problem.path for problem in problems] == [r"Audio\Doe, Ann — Harbor"]
    assert problems_named(problems) == ["09 - Chapter 9.mp3"]


def test_a_failed_download_is_found_in_any_chapter(root, read):
    folder = audiobook(root, chapters=9)
    (folder / "03 - Chapter 3.mp3").write_bytes(b"<?xml version='1.0'?><Error/>")
    assert problems_named(read()) == ["03 - Chapter 3.mp3"]
    (folder / "05 - Chapter 5.mp3").write_bytes(b"")
    assert problems_named(read()) == ["03 - Chapter 3.mp3 (and 1 more)"]


def problems_named(problems):
    return [problem.message.split(" is damaged")[0] for problem in problems]


def test_the_page_shows_a_placeholder_when_a_book_has_no_cover(covers):
    covers.mkdir()
    (covers / "7.jpg").write_bytes(picture())
    client = create_app(5123, "token", on_exit=lambda: None, covers=covers).test_client()
    headers = {"Host": "127.0.0.1:5123"}
    assert client.get("/covers/7", headers=headers).mimetype == "image/jpeg"
    assert client.get("/covers/8", headers=headers).mimetype == "image/svg+xml"
    assert client.get("/covers/..%2f7", headers=headers).status_code == 404
