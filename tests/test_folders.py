"""Windows is never really asked here: these tests check which file it would be asked to show."""
import pytest
from builders import add_copy, add_work

from epub_recommender import folders
from epub_recommender.common import show_file
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences, Source
from epub_recommender.errors import AppError

NAMES = ["Doe, Ann - Harbor.epub", "! Quillet & Co, part 1.epub", "it's 100% (new) ^x; %PATH%.epub", "Zarr\u00f6w \u2014 L\u0101ntern.epub"]


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "! The Library"
    (root / "Books").mkdir(parents=True)
    (root / "Private").mkdir()
    return root


@pytest.fixture
def show(con, root, monkeypatch):
    """Ask for the copy at this path. Returns the files that Windows was asked for."""
    asked = []
    monkeypatch.setattr(show_file, "select", asked.append)

    def show(path, library=root):
        source = Source(label="Main", path="Books", type="ebook", role="normal", collection="Main")
        copy = add_copy(con, path=path, work_id=add_work(con))
        folders.show(con, copy, Config(Library(str(library)), (source,), Libib(), Preferences(), Llm(), App()))
        return asked
    show.asked = asked
    return show


@pytest.mark.parametrize("name", NAMES)
def test_the_real_file_is_shown_whatever_its_name(root, show, name):
    (root / "Books" / name).write_bytes(b"x")
    assert show(f"Books/{name}") == [(root / "Books" / name).resolve()]


@pytest.mark.parametrize("path", ["Private/Harbor.epub", "Books/../Private/Harbor.epub", "../Harbor.epub", "Books",
                                  "C:/Windows/notepad.exe", "Books/Harbor.epub:hidden"])
def test_nothing_outside_the_source_folders_is_shown(root, show, path):
    for folder in (root / "Private", root.parent):
        (folder / "Harbor.epub").write_bytes(b"x")
    with pytest.raises(AppError, match="isn't in one of your library folders"):
        show(path)
    assert show.asked == []


def test_a_missing_file_and_a_missing_drive_are_told_apart(tmp_path, show):
    with pytest.raises(AppError, match="isn't in its folder any more"):
        show("Books/Harbor.epub")
    with pytest.raises(AppError, match="drive isn't connected"):
        show("Books/Quillet.epub", tmp_path / "Unplugged")


def test_a_paper_book_has_no_file(con):
    copy = add_copy(con, libib_id="1", medium="physical")
    with pytest.raises(AppError, match="no file"):
        folders.show(con, copy, None)


def test_a_failure_of_windows_says_where_the_file_is(root, show, monkeypatch):
    def fail(_path):
        raise OSError
    (root / "Books" / "Harbor.epub").write_bytes(b"x")
    monkeypatch.setattr(show_file, "select", fail)
    with pytest.raises(AppError, match="It's in .*Books"):
        show("Books/Harbor.epub")
