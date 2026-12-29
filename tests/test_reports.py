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
