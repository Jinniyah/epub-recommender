from dataclasses import replace
from pathlib import Path

import pytest
from builders import make_libib_csv

from epub_recommender import config, db, details, scanner, server
from epub_recommender.cli import main


def test_running_without_a_command_prepares_the_database_and_opens_the_app(monkeypatch, tmp_path):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")
    started = []
    monkeypatch.setattr(server, "serve", lambda port, open_browser: started.append((port, open_browser)))
    assert main([]) == 0
    assert main(["serve", "--no-browser"]) == 0
    assert started == [(0, True), (0, False)]
    assert len(list((tmp_path / "backups").iterdir())) == 1  # the second start backed up what the first one made


def test_scan_says_what_it_found_and_writes_the_problems_beside_the_database(monkeypatch, tmp_path, capsys):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    books = tmp_path / "Books"
    (books / "Main").mkdir(parents=True)
    (books / "Main" / "Doe, Ann — Harbor_bad.epub").write_bytes(b"x")
    (books / "Main" / "Doe, Ann — Harbor.epub").write_bytes(b"x")
    source = replace(settings.sources[0], path="Main", skip_name_patterns=("*_bad*",))
    monkeypatch.setattr(config, "load", lambda: replace(settings, library=config.Library(str(books)), sources=(source,)))
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "data" / "library.db")
    monkeypatch.setattr(details, "COVERS", tmp_path / "data" / "covers")
    monkeypatch.setattr(scanner, "SETTLE_SECONDS", 0)
    assert main(["scan"]) == 0
    out = capsys.readouterr().out
    assert "1 new, 0 changed, 0 moved, 0 missing." in out
    assert "0 names that aren't standard." in out
    assert "1 different books from 1 copies, 1 new." in out
    assert "0 titles may be the same book as another one." in out
    report = (tmp_path / "data" / "problems.csv").read_text(encoding="utf-8")
    assert report.count("Harbor_bad") == 1 and report.count("Harbor.epub") == 1  # damaged, listed once
    monkeypatch.setattr(scanner, "SETTLE_SECONDS", 9999)
    main(["scan"])
    assert "1 may still be copying" in capsys.readouterr().out


def test_scan_imports_libib_and_a_bad_export_doesnt_undo_the_scan(monkeypatch, tmp_path, capsys):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    (tmp_path / "Books" / "Main").mkdir(parents=True)
    export = make_libib_csv(tmp_path / "export.csv", [{"title": "Harbor", "tags": "paperback"}])
    settings = replace(settings, library=config.Library(str(tmp_path / "Books")),
                       sources=(replace(settings.sources[0], path="Main"),),
                       libib=replace(settings.libib, export_path=str(export)))
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "data" / "library.db")
    monkeypatch.setattr(details, "COVERS", tmp_path / "data" / "covers")
    assert main(["scan"]) == 0
    assert "Libib: 1 rows, 1 physical books and 0 withdrawn ones." in capsys.readouterr().out
    export.unlink()
    assert main(["scan"]) == 0
    assert "can't be read" in capsys.readouterr().out
    assert "export.csv" in (tmp_path / "data" / "problems.csv").read_text(encoding="utf-8")


def test_unknown_command_is_an_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["no-such-command"])
    assert stopped.value.code == 2
