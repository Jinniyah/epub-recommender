import subprocess
from pathlib import Path

import pytest

from epub_recommender.common.paths import resolve_inside


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "! Books"
    folder.mkdir()
    (folder / "quiet.epub").touch()
    (tmp_path / "private.txt").touch()
    (tmp_path / "! Books 2").mkdir()
    (tmp_path / "! Books 2" / "loud.epub").touch()
    return folder


def test_a_book_inside_any_allowed_folder_is_accepted(root):
    other = root.parent / "! Books 2"
    assert resolve_inside(other / "loud.epub", [root, other]) == (other / "loud.epub").resolve()
    assert resolve_inside(root / "x" / ".." / "QUIET.epub", [root]).name.lower() == "quiet.epub"


@pytest.mark.parametrize("inside", ["../private.txt", "x/../../private.txt", "../! Books 2/loud.epub", ".",
                                    "quiet.epub:hidden"])
def test_paths_that_leave_the_folder_are_refused(root, inside):
    with pytest.raises(ValueError, match="outside|colon"):
        resolve_inside(root / inside, [root])


def test_relative_paths_are_refused(root):
    with pytest.raises(ValueError, match="full path"):
        resolve_inside(Path("quiet.epub"), [root])


def test_a_link_that_points_outside_is_refused(root):
    outside = root.parent / "! Books 2"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "link"), str(outside)], check=True, capture_output=True)
    with pytest.raises(ValueError, match="outside"):
        resolve_inside(root / "link" / "loud.epub", [root])
