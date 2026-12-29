from pathlib import Path

import pytest
from builders import add_copy

from epub_recommender import naming_check
from epub_recommender.common.filenames import parse


@pytest.fixture
def check(con):
    def run(name, **values):
        add_copy(con, **{"path": rf"Main\{name}", "format": "epub", "title": "Quiet Harbor", "author": "Ann B. Doe"} | values)
        rows = naming_check.check(con, Path("X:/Books"))
        assert len(rows) <= 1
        return rows[0] if rows else None
    return run


@pytest.mark.parametrize("name", ["Doe, Ann — Quiet Harbor.epub", "Doe, Ann — Lantern #ZZ — Quiet Harbor.epub",
                                  "AB01 - Doe, Ann — Lantern #01-03 — Quiet Harbor.epub"])
def test_a_standard_name_isnt_listed(check, name):
    assert check(name) is None


def test_the_row_has_the_renamers_columns_and_a_name_that_is_standard(check):
    row = check("harbor_final.epub", series="Lantern", series_number=2.5)
    assert tuple(row) == naming_check.COLUMNS
    assert (row["author_last"], row["author_first"], row["series_number"]) == ("Doe", "Ann B.", "02.5")
    assert Path(row["path"]) == Path("X:/Books/Main/harbor_final.epub")
    assert row["new_filename"] == "Doe, Ann B. — Lantern #02.5 — Quiet Harbor.epub"
    book = parse(row["new_filename"].removesuffix(".epub"))
    assert (book.author, book.series, book.number, book.title) == ("Doe, Ann B.", "Lantern", 2.5, "Quiet Harbor")


@pytest.mark.parametrize("first,last,expected", [(None, None, "ZZ"), (0, None, "00"), (1, 3, "01-03"), (12, None, "12")])
def test_series_numbers_are_written_the_standard_way(check, first, last, expected):
    row = check("harbor_final.epub", series="Lantern", series_number=first, series_last_number=last)
    assert row["series_number"] == expected


def test_a_series_in_brackets_is_listed_with_the_series_moved(check):
    row = check("Doe, Ann — Quiet Harbor (Lantern Book 3).epub", author="Doe, Ann", series="Lantern", series_number=3)
    assert "brackets" in row["reason"]
    assert row["new_filename"] == "Doe, Ann — Lantern #03 — Quiet Harbor.epub"


@pytest.mark.parametrize("name,values", [
    ("Unknown, Unknown — Quiet Harbor.epub", {"author": None}),
    ("harbor_final.epub", {"author": "Homer"}),
    ("AB01 - Doe, Ann — Quiet Harbor (Lantern Book 3).epub", {"order_number": 1}),
])
def test_the_name_stays_when_a_new_one_would_lose_or_invent_something(check, name, values):
    assert check(name, **values)["new_filename"] == name


def test_the_renamer_cant_act_on_anything_but_an_epub(check):
    assert check("harbor_final.mobi", format="mobi")["path"] == r"Main\harbor_final.mobi"


def test_the_suggestion_is_allowed_as_a_windows_file_name(check):
    assert check("harbor.epub", title="Who? What: Why...")["new_filename"] == "Doe, Ann B. — Who— What— Why.epub"


def test_an_audiobook_folder_has_no_extension(check):
    assert check("harbor vol. 2", medium="audiobook")["new_filename"] == "Doe, Ann B. — Quiet Harbor"


def test_missing_books_arent_listed(check):
    assert check("harbor_final.epub", status="missing") is None
