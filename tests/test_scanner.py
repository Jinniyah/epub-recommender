import _winapi
import os
import shutil
import time
from dataclasses import replace
from pathlib import Path

import pytest
from builders import make_audio_folder, make_epub

from epub_recommender import scanner
from epub_recommender.config import Library, Source
from epub_recommender.errors import AppError
from epub_recommender.reports import Problem

BOOK = "Doe, Ann — Lantern #02 — Quiet Harbor"


def source(path="Main", **values):
    return Source(**{"label": path, "path": path, "type": "ebook", "role": "normal", "collection": "Kindle"} | values)


AUDIO = source("Audio", type="audiobook", role="audio_output", layout="folder_per_book", collection="AI audio")


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "! Books"
    (root / "Main").mkdir(parents=True)
    return root


@pytest.fixture
def scan(con, root):
    """Scan as if an hour has passed, so new files count as finished."""
    def run(*sources, now=None, **library):
        return scanner.scan(con, Library(str(root), **library), sources or (source(),), now or time.time() + 3600)
    return run


@pytest.fixture
def copies(con):
    return lambda: {Path(row["path"]).name: row for row in con.execute("SELECT * FROM copy ORDER BY id")}


def add(root, name=BOOK, folder="Main", title="Inside", author="Bo Roe"):
    return make_epub(root / folder / f"{name}.epub", title=title, author=author)


def test_a_file_becomes_a_copy_described_by_its_name(root, scan, copies):
    add(root, folder="Main/Bundle")
    assert scan().added == 1
    row = copies()[f"{BOOK}.epub"]
    assert (row["title"], row["author"], row["series"], row["series_number"]) == ("Quiet Harbor", "Doe, Ann", "Lantern", 2)
    assert (row["title_source"], row["author_source"], row["series_source"]) == ("filename",) * 3
    assert (row["path"], row["format"], row["collection"]) == (rf"Main\Bundle\{BOOK}.epub", "epub", "Kindle")
    assert (row["status"], row["version_kind"], row["work_id"]) == ("present", "original", None)


def test_unknown_series_position_stays_unknown(root, scan, copies):
    add(root, "Doe, Ann — Lantern #ZZ — Later")
    scan()
    row = copies()["Doe, Ann — Lantern #ZZ — Later.epub"]
    assert (row["series"], row["series_number"]) == ("Lantern", None)


def test_an_audio_folder_is_one_copy_whatever_folders_are_inside(root, scan, copies):
    make_audio_folder(root / "Audio" / BOOK, title="t", author="a")
    make_audio_folder(root / "Audio" / BOOK / "Disc 2", title="t", author="a")
    assert scan(AUDIO).added == 1
    row = copies()[BOOK]
    assert (row["medium"], row["format"], row["title"], row["title_source"]) == ("audiobook", "mp3", "Quiet Harbor", "folder")


def test_cleaned_comes_from_the_folder_and_never_the_name(root, scan, copies):
    add(root, "Doe, Ann — Cleaned")
    add(root, "Doe, Ann — Plain", folder="Clean")
    scan(source(), source("Clean", role="cleaned"))
    assert copies()["Doe, Ann — Cleaned.epub"]["version_kind"] == "original"
    assert copies()["Doe, Ann — Plain.epub"]["version_kind"] == "cleaned"


def test_a_dramatization_is_marked_so_it_never_passes_for_the_novel(root, scan, copies):
    make_audio_folder(root / "Audio" / "Doe, Ann — Harbor [Dramatized Adaptation]", title="t", author="a")
    scan(AUDIO)
    [row] = copies().values()
    assert (row["version_kind"], row["version_source"]) == ("dramatized", "folder")


def test_a_name_that_isnt_standard_is_read_from_the_file(root, scan, copies):
    add(root, "harbor_final")
    scan()
    row = copies()["harbor_final.epub"]
    assert (row["title"], row["author"], row["title_source"], row["author_source"]) == ("Inside", "Bo Roe", "file", "file")


def test_an_unchanged_file_isnt_opened_again(root, scan, monkeypatch):
    path = add(root, "harbor_final")
    scan()
    opened = []
    monkeypatch.setattr(scanner, "read_book", lambda path: opened.append(path) or scanner.BookFileError)
    again = scan()
    assert (opened, again.added, again.changed) == ([], 0, 0)
    monkeypatch.undo()
    make_epub(path, title="A much longer title inside", author="Bo Roe")
    assert scan().changed == 1


def test_a_damaged_file_is_still_a_copy_and_is_reported_until_its_replaced(root, scan, copies):
    path = root / "Main" / "harbor_final.epub"
    path.write_bytes(b"not a book")
    for _ in range(2):
        assert [problem.path for problem in scan().problems] == [r"Main\harbor_final.epub"]
    assert copies()["harbor_final.epub"]["title"] == "harbor_final"
    make_epub(path, title="Inside", author="Bo Roe")
    assert scan().problems == []
    assert copies()["harbor_final.epub"]["title"] == "Inside"


def test_skip_rules(root, scan, copies):
    kept = add(root)
    for folder in ("Main/Originals", "Main/originals", "Main/Software", "Main/.hidden"):
        add(root, "Doe, Ann — No", folder=folder)
    for name in ("list.csv", "guide.pdf", "note.txt", "~$draft.epub", "old.mobi"):
        (root / "Main" / name).write_bytes(b"x")
    scan(source(skip_dirs=("Originals",)), exclude=("main/software",), skip_extensions=(".MOBI",))
    assert list(copies()) == [kept.name]


def test_failed_cleans_are_skipped_and_listed_for_replacing(root, scan, copies):
    add(root, "Doe, Ann — Harbor_cln_ERROR")
    result = scan(source(skip_name_patterns=("*_cln_ERROR*",)))
    assert copies() == {}
    assert result.problems == [Problem(r"Main\Doe, Ann — Harbor_cln_ERROR.epub",
                                       "This is marked as corrupted. Replace it.")]


def test_a_book_folder_marked_corrupted_is_left_out_until_the_mark_is_removed(root, scan, copies):
    audio = replace(AUDIO, skip_name_patterns=("*_corrupted",))
    folder = make_audio_folder(root / "Audio" / BOOK, title="t", author="a")
    scan(audio)
    before = copies()[BOOK]["id"]
    marked = folder.rename(folder.with_name(f"{BOOK}_corrupted"))
    result = scan(audio)
    assert (result.added, result.missing, copies()[BOOK]["status"]) == (0, 1, "missing")
    assert [problem.path for problem in result.problems] == [rf"Audio\{BOOK}_corrupted"]
    make_audio_folder(marked, title="t", author="a", chapters=3)  # the broken chapters are replaced
    marked.rename(folder)
    result = scan(audio)
    assert (result.added, result.problems) == (0, [])
    assert (copies()[BOOK]["id"], copies()[BOOK]["status"]) == (before, "present")


def test_links_are_not_followed(root, scan, copies, tmp_path):
    outside = add(tmp_path, folder="Outside").parent
    _winapi.CreateJunction(str(outside), str(root / "Main" / "Linked"))
    scan()
    assert copies() == {}


def test_only_enabled_sources_are_scanned_and_a_source_inside_another_is_its_own(root, scan, copies):
    add(root)
    add(root, "Doe, Ann — Second", folder="Main/Second")
    scan(source(), source(r"Main\Second", enabled=False))
    assert list(copies()) == [f"{BOOK}.epub"]
    scan(source(), source(r"Main\Second", collection="Kindle 2"))
    assert copies()["Doe, Ann — Second.epub"]["collection"] == "Kindle 2"


def test_a_deleted_file_is_missing_and_can_come_back_with_the_same_id(root, scan, copies):
    path = add(root)
    scan()
    before = copies()[path.name]["id"]
    kept = shutil.copy2(path, root / "aside")
    path.unlink()
    assert scan().missing == 1
    assert copies()[path.name]["status"] == "missing"
    assert scan().missing == 0  # already known
    shutil.move(kept, path)
    scan()
    assert (copies()[path.name]["id"], copies()[path.name]["status"]) == (before, "present")


def test_a_renamed_or_moved_file_is_the_same_copy(root, scan, copies):
    path = add(root)
    scan()
    before = copies()[path.name]["id"]
    (root / "Main" / "Doe").mkdir()
    path.rename(root / "Main" / "Doe" / "Doe, Ann — Lantern #03 — Quiet Harbour.epub")
    result = scan()
    assert (result.added, result.moved, result.missing) == (0, 1, 0)
    row = copies()["Doe, Ann — Lantern #03 — Quiet Harbour.epub"]
    assert (row["id"], row["title"], row["series_number"]) == (before, "Quiet Harbour", 3)


def test_a_file_that_could_be_either_of_two_moved_copies_is_new(root, scan, copies):
    one = add(root, "Doe, Ann — One")
    two = Path(shutil.copy2(one, one.with_name("Doe, Ann — Two.epub")))
    scan()
    one.rename(one.with_name("Doe, Ann — Three.epub"))
    two.unlink()
    result = scan()
    assert (result.added, result.moved, result.missing) == (1, 0, 2)


def test_books_are_never_called_missing_when_a_folder_cant_be_read(root, scan, copies):
    path = add(root)
    scan()
    (root / "Main").rename(root / "Elsewhere")
    result = scan()
    assert (result.missing, len(result.problems), copies()[path.name]["status"]) == (0, 1, "present")
    root.rename(root.with_name("Unplugged"))
    with pytest.raises(AppError, match="can't be found"):
        scan()
    assert copies()[path.name]["status"] == "present"


def test_a_source_folder_renamed_here_and_in_the_settings_keeps_its_copies(root, scan, copies):
    path = add(root)
    scan()
    before = copies()[path.name]["id"]
    (root / "Main").rename(root / "Renamed")
    result = scan(source("Renamed"))
    assert (result.added, result.moved, result.missing, len(copies())) == (0, 1, 0, 1)
    assert (copies()[path.name]["id"], copies()[path.name]["path"]) == (before, rf"Renamed\{path.name}")


def test_books_of_a_source_removed_from_the_settings_are_missing(root, scan, copies):
    path = add(root)
    scan()
    assert scan(source("Other", enabled=False)).missing == 1
    assert copies()[path.name]["status"] == "missing"


def test_copies_of_a_disabled_source_are_left_alone(root, scan, copies):
    path = add(root)
    scan()
    path.unlink()
    scan(source(enabled=False), AUDIO)
    assert copies()[path.name]["status"] == "present"


def test_a_file_that_may_still_be_copying_waits_for_the_next_scan(root, scan, copies):
    path = add(root)
    os.utime(path, (1, 1))  # a copied file keeps its old date, but was created here just now
    result = scan(now=time.time())
    assert (result.unfinished, copies()) == (1, {})
    scan()
    path.write_bytes(path.read_bytes() + b"more")
    result = scan(now=time.time())
    assert (result.unfinished, result.missing, copies()[path.name]["status"]) == (1, 0, "present")


def test_a_file_stamped_just_ahead_of_the_clock_is_still_new(root, scan, copies):
    path = add(root)
    assert scan(now=path.stat().st_mtime - 0.01).unfinished == 1


def test_a_manual_correction_is_never_overwritten(con, root, scan, copies):
    path = add(root)
    scan()
    con.execute("UPDATE copy SET title = 'Mine', title_source = 'manual', series_number = 9, series_source = 'manual'")
    path.rename(path.with_name("Roe, Bo — Other #01 — Theirs.epub"))
    scan()
    row = copies()["Roe, Bo — Other #01 — Theirs.epub"]
    assert (row["title"], row["series"], row["series_number"], row["author"]) == ("Mine", "Lantern", 9, "Roe, Bo")


def test_the_scan_changes_nothing_in_the_library(root, scan):
    add(root)
    add(root, "harbor_final")
    make_audio_folder(root / "Audio" / BOOK, title="t", author="a")
    def listing():
        return sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file())
    before = listing()
    scan(source(), AUDIO)
    assert listing() == before


def test_audio_that_isnt_one_book_per_folder_is_reported(root, scan, copies):
    (root / "Audio" / "Empty").mkdir(parents=True)
    (root / "Audio" / "loose.mp3").write_bytes(b"x")
    assert [problem.path for problem in scan(AUDIO).problems] == [r"Audio\Empty", r"Audio\loose.mp3"]
    assert copies() == {}


def test_a_series_inside_the_file_is_used_without_guessing_its_position(root, scan, copies):
    make_epub(root / "Main" / "one.epub", title="One", author="Bo Roe", series="Lantern", number="2.5")
    make_epub(root / "Main" / "two.epub", title="Two", author="Bo Roe", series="Lantern", number="second")
    make_epub(root / "Main" / "three.epub", title="Three", author="Bo Roe", series="Lantern", number="nan")
    scan()
    places = {name: (row["series"], row["series_number"], row["series_source"]) for name, row in copies().items()}
    assert places == {"one.epub": ("Lantern", 2.5, "file"), "two.epub": ("Lantern", None, "file"),
                      "three.epub": ("Lantern", None, "file")}
