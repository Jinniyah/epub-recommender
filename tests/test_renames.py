"""Renaming library files. Every file here is made up and lives in a temporary folder."""
import os
import time

import pytest
from builders import add_row, make_epub

from epub_recommender import catalog, db, edits, renames, scanner, series
from epub_recommender import names as series_names
from epub_recommender.common.csv_files import read_csv
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences, Source
from epub_recommender.errors import AppError
from epub_recommender.pages import add_pages
from epub_recommender.web import create_app

QUIET = "Doe, Ann — Lantern #ZZ — Quiet Lake"
QUIET_2 = "Doe, Ann — Lantern #02 — Quiet Lake"
SOURCES = (Source("Books", "Books", "ebook", "normal", "Main"), Source("Clean", "Clean", "ebook", "cleaned", "Main"),
           Source("Audio", "Audio", "audiobook", "normal", "Main", layout="folder_per_book"))


@pytest.fixture
def con(tmp_path):
    db.migrate(tmp_path / "data" / "library.db")
    connection = db.connect(tmp_path / "data" / "library.db")
    yield connection
    connection.close()


@pytest.fixture
def root(tmp_path):
    for source in SOURCES:
        (tmp_path / "library" / source.path).mkdir(parents=True)
    return tmp_path / "library"


@pytest.fixture
def settings(root):
    return Config(Library(str(root)), SOURCES, Libib(), Preferences(), Llm(), App())


@pytest.fixture
def scan(con, settings):
    def scan():
        found = scanner.scan(con, settings.library, settings.sources, now=time.time() + 9999)
        catalog.update_works(con)
        series.place_works(con)
        return found
    return scan


@pytest.fixture
def files(root, scan):
    """Put these files into the library and scan. A path in Audio is a folder with one audio file."""
    def files(*paths):
        for place, path in enumerate(paths):
            if path.startswith("Audio"):
                (root / path).mkdir(parents=True)
                (root / path / "01.mp3").write_bytes(b"x" * (place + 1))
            else:
                make_epub(root / path, title=f"Inside {place}", author="Roe, Bo")
        scan()
    return files


@pytest.fixture
def edit(con):
    """Correct the only book, or the one with this title. Returns its ID."""
    def edit(book=None, **typed):
        [work] = con.execute("SELECT id FROM work WHERE ?1 IS NULL OR title = ?1", (book,)).fetchone()
        now = edits.details(con, work)
        number = now["number"].value
        sent = {"title": now["title"].value, "authors": edits.in_words(now["authors"].value), "series": now["series"].value,
                "number": "" if number is None else f"{number:g}", "description": "", "start": ""}
        edits.save(con, work, dict.fromkeys(edits.SCORES, "0") | sent | typed)
        return work
    return edit


@pytest.fixture
def rename(con, settings):
    """Say OK to every new name of this book."""
    def rename(work, after=0):
        [book] = renames.waiting(con, work)
        return renames.rename(con, settings, work, {str(file.copy): file.new for file in book.files}, after)
    return rename


@pytest.fixture
def names(root):
    """Everything in the library, as a set of paths."""
    return lambda: {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}


def new_names(con):
    return [file.new for book in renames.waiting(con) for file in book.files]


# ---- Which new name

@pytest.mark.parametrize(("old", "typed", "new"), [
    (QUIET, {"number": "2"}, QUIET_2),
    (QUIET, {"number": "2.5"}, "Doe, Ann — Lantern #02.5 — Quiet Lake"),
    (QUIET_2, {"number": ""}, QUIET),
    (QUIET_2, {"series": ""}, "Doe, Ann — Quiet Lake"),
    (QUIET_2, {"series": "Plumwick"}, "Doe, Ann — Plumwick #02 — Quiet Lake"),
    (QUIET_2, {"authors": "Bo Roe"}, "Roe, Bo — Lantern #02 — Quiet Lake"),
    (QUIET_2, {"authors": "Ann Doe and Bo Roe"}, "Doe, Ann; Roe, Bo — Lantern #02 — Quiet Lake"),
    ("Doe, Ann — Quiet Lake", {"series": "Lantern", "number": "1"}, "Doe, Ann — Lantern #01 — Quiet Lake"),
    ("AB01 - " + QUIET, {"number": "2"}, "AB01 - " + QUIET_2),
    ("Doe, Ann — Lantern #01-03 — Quiet Lake", {"title": "Quillet"}, "Doe, Ann — Lantern #01-03 — Quillet"),
    (QUIET_2, {"title": 'Quillet: a "what?"'}, "Doe, Ann — Lantern #02 — Quillet— a —what——"),
    (QUIET_2, {"title": "Quillet..."}, "Doe, Ann — Lantern #02 — Quillet"),
    (QUIET_2, {"title": "Quillet"}, "Doe, Ann — Lantern #02 — Quillet"),
])
def test_only_the_corrected_parts_of_a_name_change(con, files, edit, rename, scan, names, old, typed, new):
    files(f"Books/{old}.epub")
    work = edit(**typed)
    assert new_names(con) == [f"{new}.epub"]
    assert rename(work).skipped == []
    assert names() == {f"Books/{new}.epub"}
    found = scan()
    assert (found.added, found.moved, found.changed, found.missing) == (0, 0, 0, 0)
    assert new_names(con) == []


def test_files_without_a_correction_never_get_a_new_name(con, files):
    files("Books/Doe, Ann  —  Lantern #2 — Quiet Lake.epub", "Books/quillet.epub")
    assert new_names(con) == []


def test_a_number_never_goes_to_a_copy_that_names_another_series(con, files, edit):
    files(f"Books/{QUIET}.epub", "Clean/Doe, Ann — Zarrow #07 — Quiet Lake.epub", "Audio/Doe, Ann — Plumwick #ZZ — Quiet Lake")
    work = edit(series="Lantern", number="")
    with con:
        [lantern] = con.execute("SELECT series_id FROM work").fetchone()
        series_names.add_series_alias(con, lantern, "Plumwick")
    edit(number="2")
    assert con.execute("SELECT s.name FROM work w JOIN series s ON s.id = w.series_id WHERE w.id = ?", (work,)).fetchone()[0] == "Lantern"
    assert set(new_names(con)) == {f"{QUIET_2}.epub", "Doe, Ann — Plumwick #02 — Quiet Lake"}


@pytest.mark.parametrize("typed", [{"title": "Quillet", "authors": "Ann Doe"}, {"title": "Quillet (Abridged)", "authors": "Ann Doe"}])
def test_a_version_mark_in_the_old_name_is_never_lost(con, files, edit, rename, scan, typed):
    files("Books/quillet (Dramatized Adaptation).epub")
    done = rename(edit(**typed))
    assert done.skipped == []
    scan()
    assert con.execute("SELECT version_kind FROM copy").fetchone()[0] == ("dramatized" if typed["title"] == "Quillet" else "abridged")


def test_a_rating_or_description_is_no_reason_to_rename(con, files, edit):
    files(f"Books/{QUIET}.epub")
    edit(description="Made up.")
    assert new_names(con) == []


def test_an_accepted_number_from_a_lookup_is_offered(con, files, scan):
    files(f"Books/{QUIET}.epub")
    [work] = con.execute("SELECT id FROM work").fetchone()
    with con:
        con.execute("UPDATE work SET series_number = 2, series_number_source = 'authority' WHERE id = ?", (work,))
    assert new_names(con) == [f"{QUIET_2}.epub"]


# ---- Renaming

def test_every_copy_is_renamed_and_an_audiobook_only_as_a_folder(con, root, files, edit, rename, names):
    files(f"Books/{QUIET}.epub", f"Clean/{QUIET}.epub", f"Audio/{QUIET}")
    before = (root / "Books" / f"{QUIET}.epub").read_bytes()
    done = rename(edit(number="2"))
    assert names() == {f"Books/{QUIET_2}.epub", f"Clean/{QUIET_2}.epub", f"Audio/{QUIET_2}/01.mp3"}
    assert renames.in_words(done.renamed) == "the ebook, the cleaned ebook and the audiobook folder"
    assert (root / "Books" / f"{QUIET_2}.epub").read_bytes() == before


def test_a_taken_name_is_skipped_and_never_overwritten(con, root, files, edit, rename):
    files(f"Books/{QUIET}.epub", f"Clean/{QUIET}.epub")
    work = edit(number="2")
    (root / "Books" / f"{QUIET_2}.epub").write_bytes(b"another file")
    done = rename(work)
    assert done.renamed == ["cleaned ebook"]
    [(what, problem)] = done.skipped
    assert what == "ebook" and "already something" in problem
    assert (root / "Books" / f"{QUIET_2}.epub").read_bytes() == b"another file"
    assert (root / "Books" / f"{QUIET}.epub").is_file()


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to rename an open file")
def test_an_open_file_is_skipped_and_can_be_tried_again(con, root, files, edit, rename, settings, names):
    files(f"Books/{QUIET}.epub", f"Clean/{QUIET}.epub")
    work = edit(number="2")
    with (root / "Clean" / f"{QUIET}.epub").open("rb"):
        first = rename(work)
    assert first.renamed == ["ebook"] and "open in another program" in first.skipped[0][1]
    again = rename(work, after=first.number)
    assert (again.number, again.renamed, again.skipped) == (first.number, ["ebook", "cleaned ebook"], [])
    assert renames.undo(con, settings, again.number) == []
    assert names() == {f"Books/{QUIET}.epub", f"Clean/{QUIET}.epub"}


def test_a_name_that_is_too_long_is_skipped(files, edit, rename, names):
    files(f"Books/{QUIET}.epub")
    done = rename(edit(title="Quillet " * 32))
    assert done.skipped == [("ebook", "the new name is too long")]
    assert names() == {f"Books/{QUIET}.epub"}


def test_only_capital_letters_can_change(con, root, files, edit, rename):
    files("Books/Doe, Ann — quiet lake.epub")
    assert rename(edit(title="Quiet Lake")).skipped == []
    assert os.listdir(root / "Books") == ["Doe, Ann — Quiet Lake.epub"]


def test_a_file_outside_the_source_folders_is_never_renamed(con, root, files, edit, rename):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    private = make_epub(root / "Private" / f"{QUIET}.epub", title="Quillet", author="Poe, Cy")
    with con:
        con.execute("UPDATE copy SET path = ?", (os.path.join("Books", "..", "Private", private.name),))
    assert "isn't in one of your library folders" in rename(work).skipped[0][1]
    assert private.is_file()


def test_only_the_names_that_the_reader_saw_are_used(con, files, edit, settings, names):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    [copy] = con.execute("SELECT id FROM copy").fetchone()
    for sent in ({}, {str(copy): "Zarrow.epub"}, {"999": f"{QUIET_2}.epub"}, {str(copy): "../Quillet.epub"}):
        with pytest.raises(AppError, match="names have changed"):
            renames.rename(con, settings, work, sent)
    assert names() == {f"Books/{QUIET}.epub"}


def test_a_missing_drive_is_named(con, root, files, edit, rename):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    root.rename(root.with_name("gone"))
    assert "drive isn't connected" in rename(work).skipped[0][1]


# ---- Undo, and an interruption

def test_undo_gives_back_the_old_names_and_asks_again(con, files, edit, rename, settings, names, scan):
    files(f"Books/{QUIET}.epub", f"Audio/{QUIET}")
    done = rename(edit(number="2"))
    assert renames.undo(con, settings, done.number) == []
    assert names() == {f"Books/{QUIET}.epub", f"Audio/{QUIET}/01.mp3"}
    scan()
    assert new_names(con) == [f"{QUIET_2}.epub", QUIET_2]
    with pytest.raises(AppError, match="already undone"):
        renames.undo(con, settings, done.number)


def test_undo_never_overwrites_either(con, root, files, edit, rename, settings, names):
    files(f"Books/{QUIET}.epub", f"Clean/{QUIET}.epub")
    done = rename(edit(number="2"))
    (root / "Books" / f"{QUIET}.epub").write_bytes(b"new here")
    [problem] = renames.undo(con, settings, done.number)
    assert "already something" in problem
    assert (root / "Books" / f"{QUIET}.epub").read_bytes() == b"new here"
    assert renames.done(con, done.number).renamed == ["ebook"]  # so that one can still be undone
    assert names() == {f"Books/{QUIET}.epub", f"Books/{QUIET_2}.epub", f"Clean/{QUIET}.epub"}


def test_undoing_the_correction_after_a_rename_offers_the_old_name(con, files, edit, rename, scan):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    rename(work)
    scan()
    edits.undo_detail(con, work, "number")
    assert new_names(con) == [f"{QUIET}.epub"]


def test_a_correction_cannot_be_taken_back_whole_after_a_rename(con, files, edit, rename, settings):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    [change] = con.execute("SELECT id FROM event_log WHERE kind = 'edited'").fetchone()
    done = rename(work)
    with pytest.raises(AppError, match="files were renamed"):
        edits.take_back(con, change)
    renames.undo(con, settings, done.number)
    edits.take_back(con, change)
    assert new_names(con) == []


def stop(monkeypatch, name, before):
    """The app stops right before, or right after, Windows renames the file with this name."""
    real = os.rename

    def rename(old, new):
        if old.name == name and not before:
            real(old, new)
        if old.name == name:
            raise KeyboardInterrupt
        real(old, new)
    monkeypatch.setattr(renames.os, "rename", rename)


@pytest.mark.parametrize("before", [True, False])
def test_a_stop_halfway_can_still_be_undone(con, files, edit, rename, settings, names, get, tmp_path, monkeypatch, before):
    files(f"Books/{QUIET}.epub", f"Audio/{QUIET}")
    work = edit(number="2")
    with monkeypatch.context() as patch:
        stop(patch, QUIET, before)  # the second file
        with pytest.raises(KeyboardInterrupt):
            rename(work)
    assert "Last renamed" in get("/changes").text
    assert len(read_csv(tmp_path / "data" / renames.FILE)) == (1 if before else 2)
    [last] = renames.latest(con, 10)
    assert (last["work"], last["files"]) == (work, 1 if before else 2)
    assert renames.undo(con, settings, last["id"]) == []
    assert names() == {f"Books/{QUIET}.epub", f"Audio/{QUIET}/01.mp3"}
    assert renames.latest(con, 10) == []


@pytest.mark.parametrize("typed", [{"number": "2"}, {"title": "Quillet"}])
def test_a_scan_after_a_stop_breaks_nothing(con, root, files, edit, rename, scan, settings, get, names, monkeypatch, typed):
    """Two files that look the same to a scan, so it can't see that one of them was renamed."""
    files(f"Books/{QUIET}.epub", "Books/Poe, Cy — Zarrow.epub")
    twin = root / "Books" / f"{QUIET}.epub"
    (root / "Books" / "Poe, Cy — Zarrow.epub").write_bytes(twin.read_bytes())
    os.utime(root / "Books" / "Poe, Cy — Zarrow.epub", ns=(twin.stat().st_mtime_ns,) * 2)
    scan()
    work = edit("Quiet Lake", **typed)
    with monkeypatch.context() as patch:
        stop(patch, f"{QUIET}.epub", before=False)
        with pytest.raises(KeyboardInterrupt):
            rename(work)
    with con:  # as if another gone file had the same stamp, which makes a scan add the new name as a new copy
        con.execute("UPDATE copy SET file_stamp = 'other' WHERE work_id = ?", (work,))
    assert scan().added == 1
    assert get("/changes").status_code == 200
    assert con.execute("SELECT count(*) FROM copy").fetchone()[0] == 2
    assert con.execute("SELECT work_id, status FROM copy WHERE path LIKE '%Lantern%'").fetchall()[0][:] == (work, "present")
    [last] = renames.latest(con, 10)
    assert renames.undo(con, settings, last["id"]) == []
    assert f"Books/{QUIET}.epub" in names()


@pytest.mark.parametrize("renamed", [True, False])
def test_after_an_interruption_the_list_says_what_was_renamed(con, root, files, edit, settings, renamed):
    """The app stopped right before or right after Windows renamed the file."""
    files(f"Books/{QUIET}.epub")
    edit(number="2")
    old, new = (os.path.join("Books", f"{name}.epub") for name in (QUIET, QUIET_2))
    with con:
        add_row(con, "renamed_file", copy_id=con.execute("SELECT id FROM copy").fetchone()[0], old_path=old, new_path=new)
    if renamed:
        (root / old).rename(root / new)
    renames.settle(con, settings)
    assert [row["done"] for row in con.execute("SELECT done FROM renamed_file")] == ([1] if renamed else [])
    assert con.execute("SELECT path FROM copy").fetchone()[0] == (new if renamed else old)


# ---- The list of old and new names

def test_the_list_has_every_old_name_that_is_no_longer_used(con, tmp_path, files, edit, rename, settings):
    files(f"Books/{QUIET}.epub", "Books/Poe, Cy — quillet.epub")
    lists = tmp_path / "list.csv"
    done = rename(edit("Quiet Lake", number="2"))
    rename(edit("quillet", title="Quillet"))  # the same name for Windows, so there's nothing to clear
    assert renames.save_list(con, lists)
    assert [(row["old_name"], row["new_name"], row["folder"]) for row in read_csv(lists)] == [(f"{QUIET}.epub", f"{QUIET_2}.epub", "Books")]
    renames.undo(con, settings, done.number)
    renames.save_list(con, lists)
    assert [(row["old_name"], row["new_name"]) for row in read_csv(lists)] == [(f"{QUIET_2}.epub", f"{QUIET}.epub")]


def test_a_list_that_is_open_in_excel_is_no_reason_to_stop(con, tmp_path, monkeypatch):
    def locked(*_):
        raise PermissionError
    monkeypatch.setattr(renames, "write_csv", locked)
    assert not renames.save_list(con, tmp_path / "list.csv")


# ---- The pages

@pytest.fixture
def app(con, settings, tmp_path):
    app = create_app(5123, "synthetic-token", on_exit=lambda: None, covers=tmp_path)
    add_pages(app, settings, tmp_path / "data" / "library.db", None, covers=tmp_path, wish_csv=tmp_path / "data" / "wish_list.csv")
    return app


@pytest.fixture
def post(app):
    own = {"Host": "127.0.0.1:5123", "Origin": "http://127.0.0.1:5123", "X-Launch-Token": "synthetic-token"}
    return lambda path, **data: app.test_client().post(path, headers=own, json=data)


@pytest.fixture
def get(app):
    return lambda path: app.test_client().get(path, headers={"Host": "127.0.0.1:5123"})


def form(con, work, **typed):
    now = edits.details(con, work)
    return {"title": now["title"].value, "authors": edits.in_words(now["authors"].value), "series": now["series"].value,
            "number": "", "start": "",
            "description": "", **typed}


def test_saving_details_asks_about_the_files_and_nothing_is_renamed_before_the_ok(con, files, get, post, names, tmp_path):
    files(f"Books/{QUIET}.epub", f"Audio/{QUIET}")
    [work] = con.execute("SELECT id FROM work").fetchone()
    assert post(f"/books/{work}/edit", **form(con, work, number="2")).json["go"] == f"/books/{work}/files"
    page = get(f"/books/{work}/files").text
    assert "Rename 2 files to match?" in page and f"{QUIET}.epub" in page and f"{QUIET_2}.epub" in page
    assert names() == {f"Books/{QUIET}.epub", f"Audio/{QUIET}/01.mp3"}
    assert post(f"/books/{work}/edit", **form(con, work, number="2", description="Made up.")).json[
        "go"] == f"/books/{work}"  # not asked twice

    [book] = renames.waiting(con)
    go = post(f"/books/{work}/rename", names={str(file.copy): file.new for file in book.files}).json["go"]
    page = get(go).text
    assert "All done" in page and "the ebook and the audiobook folder" in page and renames.FILE in page
    assert (tmp_path / "data" / renames.FILE).is_file()
    assert get(f"/books/{work}/files").location == f"/books/{work}"
    assert post(f"{go}/undo", go=True).json == {"go": f"/books/{work}/files", "message": "The old file names are back."}
    assert names() == {f"Books/{QUIET}.epub", f"Audio/{QUIET}/01.mp3"}


def test_a_skipped_file_is_explained_and_never_a_dead_end(con, root, files, edit, get, post):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    taken = root / "Books" / f"{QUIET_2}.epub"
    taken.write_bytes(b"x")
    [book] = renames.waiting(con)
    go = post(f"/books/{work}/rename", names={str(book.files[0].copy): book.files[0].new}).json["go"]
    page = get(go).text
    assert "0 files renamed, 1 skipped" in page and "already something" in page and "Try the skipped one again" in page
    assert "Left alone" in get(f"{go}?done=1").text
    taken.unlink()
    again = post(f"/books/{work}/rename", names={str(book.files[0].copy): book.files[0].new}, after=int(go.split("/")[-1]))
    assert again.json["go"] == go and "All done" in get(go).text


def test_the_waiting_list_shows_a_few_books_and_each_gets_its_own_ok(con, files, edit, get, post, names):
    files(*(f"Books/Doe, Ann — Lantern #ZZ — Quillet {letter}.epub" for letter in "ABCDEFGHIJKL"))
    for letter in "ABCDEFGHIJKL":
        edit(f"Quillet {letter}", authors="Bo Roe")
    page = get("/changes").text
    assert "12 books have file names" in page and page.count("OK, rename</button>") == 10 and "Showing 10 of 12" in page
    assert get("/changes?names=2").text.count("OK, rename</button>") == 12
    book = renames.waiting(con)[0]
    done = post(f"/books/{book.work}/rename", here=True, names={str(book.files[0].copy): book.files[0].new}).json
    assert done["message"] == "Renamed for “Quillet A”: the ebook."
    assert sum("Roe, Bo" in name for name in names()) == 1
    assert post(done["undo"]["url"]).json["message"] == "The old file names are back."


def test_keeping_the_old_names_takes_a_book_off_the_list_until_its_details_change(con, files, edit, get, post):
    files(f"Books/{QUIET}.epub")
    work = edit(number="2")
    kept = post(f"/books/{work}/keep-names").json
    assert "waiting for your OK" not in get("/changes").text
    edit(number="3")
    assert "1 book has a file name that doesn&#39;t match" in get("/changes").text
    edit(number="2")
    assert "waiting for your OK" not in get("/changes").text
    post(kept["undo"]["url"], **kept["undo"]["data"])
    assert "waiting for your OK" in get("/changes").text


def test_the_demo_never_offers_to_rename(app, con, files, edit, get):
    files(f"Books/{QUIET}.epub")
    edit(number="2")
    app.config["DEMO"] = True
    assert "waiting for your OK" not in get("/changes").text
