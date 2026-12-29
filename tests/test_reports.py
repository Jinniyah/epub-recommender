import pytest

from epub_recommender import reports
from epub_recommender.common.csv_files import read_csv
from epub_recommender.errors import AppError


def test_a_report_is_replaced_by_each_scan(tmp_path):
    report = tmp_path / "problems.csv"
    reports.write(report, ("File",), [{"File": "=a.epub"}])
    assert read_csv(report) == [{"File": "=a.epub"}]
    reports.write(report, ("File",), [])
    assert read_csv(report) == []


def test_a_report_open_in_excel_gives_a_clear_message(tmp_path, monkeypatch):
    def locked(*args):
        raise PermissionError
    monkeypatch.setattr(reports, "write_csv", locked)
    with pytest.raises(AppError, match="open in another program"):
        reports.write(tmp_path / "problems.csv", (), [])


def test_a_list_saved_by_excel_can_be_read_in_either_format(tmp_path):
    path = tmp_path / "authors.csv"
    for encoding in ("utf-8-sig", "cp1252"):
        path.write_text("Name\n\"Doé, Ann\"\n", encoding=encoding)
        assert reports.read_edited(path, ("Name",)) == [{"Name": "Doé, Ann"}]


@pytest.mark.parametrize("content,message", [(b"Other\nx\n", "missing a column"), (b"Name\n\x81\n", "CSV UTF-8")])
def test_a_list_that_cant_be_used_says_why(tmp_path, content, message):
    path = tmp_path / "authors.csv"
    path.write_bytes(content)
    with pytest.raises(AppError, match=message):
        reports.read_edited(path, ("Name",))


def test_a_list_still_open_in_excel_must_be_closed_first(tmp_path):
    path = tmp_path / "authors.csv"
    path.write_text("Name\n")
    path.chmod(0o444)  # refuses writing, as Excel's lock does
    with pytest.raises(AppError, match="open in another program"):
        reports.read_edited(path, ("Name",))
