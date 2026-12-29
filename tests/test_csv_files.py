import csv

import pytest

from epub_recommender.common.csv_files import read_csv, write_csv


@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1", "'=1", "''@x"])
def test_cells_that_look_like_formulas_are_escaped_and_come_back_unchanged(tmp_path, text):
    write_csv(tmp_path / "out.csv", ["title"], [{"title": text}])
    with (tmp_path / "out.csv").open(encoding="utf-8-sig", newline="") as file:
        assert list(csv.reader(file))[1] == ["'" + text]
    assert read_csv(tmp_path / "out.csv") == [{"title": text}]


def test_ordinary_text_is_left_alone(tmp_path):
    rows = [{"title": "Qui\u00e9t \u2014 \u9759\u304b, \"one\"\nline", "note": "'Tis"}, {"title": "a=b", "note": ""}]
    write_csv(tmp_path / "out.csv", ["title", "note"], rows)
    assert read_csv(tmp_path / "out.csv") == rows


def test_file_starts_with_the_mark_excel_needs_for_accents(tmp_path):
    write_csv(tmp_path / "new" / "out.csv", ["title"], [])
    assert (tmp_path / "new" / "out.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def test_numbers_are_not_escaped(tmp_path):
    write_csv(tmp_path / "out.csv", ["score"], [{"score": -1.5}])
    assert read_csv(tmp_path / "out.csv") == [{"score": "-1.5"}]


def test_files_without_a_mark_and_rows_with_missing_or_extra_cells_are_read(tmp_path):
    (tmp_path / "in.csv").write_text("a,b\n1\n1,2,3\n", encoding="utf-8")
    assert read_csv(tmp_path / "in.csv") == [{"a": "1", "b": ""}, {"a": "1", "b": "2"}]
