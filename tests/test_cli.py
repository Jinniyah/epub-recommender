import json
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from builders import add_copy, add_row, add_work, make_libib_csv

from epub_recommender import (
    api_keys,
    catalog,
    config,
    db,
    descriptions,
    details,
    ingest,
    people,
    profiles,
    scanner,
    series,
    series_numbers,
    server,
)
from epub_recommender.cli import main
from epub_recommender.common import llm
from epub_recommender.common.authorities import Place
from epub_recommender.common.csv_files import read_csv, write_csv
from epub_recommender.common.normalize import title_key
from epub_recommender.errors import AppError


def test_running_without_a_command_prepares_the_database_and_opens_the_app(monkeypatch, tmp_path):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")
    started = []
    monkeypatch.setattr(server, "serve", lambda settings, database, open_browser: started.append((database.name, open_browser)))
    assert main([]) == 0
    assert main(["serve", "--no-browser"]) == 0
    assert started == [("library.db", True), ("library.db", False)]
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
    assert "0 series may be the same as, or part of, another one." in out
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


def test_answers_are_read_once_even_if_the_scan_fails(con, monkeypatch, tmp_path):
    add_copy(con, path="1.epub", title="One", title_source="filename", author="Doe, Ann", series="Lantern")
    catalog.update_works(con)
    series.place_works(con)
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    for module, column in ((people, people.PREFERRED), (series, series.PREFERRED)):
        module.update_list(con, tmp_path / module.FILE)
        [row] = read_csv(tmp_path / module.FILE)
        write_csv(tmp_path / module.FILE, module.COLUMNS, [row | {column: "Changed, Name"}])

    def fail(*args):
        raise AppError("The library isn't there.")
    monkeypatch.setattr(scanner, "scan", fail)
    with pytest.raises(AppError, match="isn't there"):
        ingest.run(con, settings, tmp_path / "covers", tmp_path, lambda done, total: None)
    for module, column in ((people, people.PREFERRED), (series, series.PREFERRED)):
        assert {row[column] for row in read_csv(tmp_path / module.FILE)} == {"Changed, Name"}
    assert len(read_csv(tmp_path / people.FILE)) == 2  # both names, so the list was written again


def test_unknown_romance_pairings_are_counted_in_the_problems(con, monkeypatch, tmp_path, profile):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(scanner, "scan", lambda *args: scanner.Result())
    add_copy(con, path="1.epub", title="Harbor", title_source="filename", author="Doe, Ann")

    def problems():
        found = ingest.run(con, settings, tmp_path / "covers", tmp_path, lambda done, total: None).problems
        return [problem.message for problem in found if problem.path == "Book profiles"]
    assert problems() == []
    profile["scores"]["romance"]["value"] = 1
    with con:
        add_row(con, "profile", work_id=con.execute("SELECT work_id FROM copy").fetchone()[0], model="m",
                prompt_version=profiles.VERSION,
                data=json.dumps(profile | {"romance_pairing": [{"pairing": "unknown", "role": "main"}]}))
    [message] = problems()
    assert message.startswith("1 books have an unknown romance pairing.")


def test_numbers_sends_nothing_unless_told_to(monkeypatch, tmp_path, capsys):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")
    db.migrate(db.DATABASE_PATH)
    with closing(db.connect(db.DATABASE_PATH)) as con:
        add_copy(con, path="1.epub", title="One", title_source="filename", author="Doe, Ann", series="Lantern")
        catalog.update_works(con)
        series.place_works(con)
    sent = []
    monkeypatch.setattr(series_numbers, "ask_services", lambda: {"ISFDB": lambda *asked: sent.append(asked) or Place("Lantern", 3)})
    assert main(["numbers"]) == 0
    assert sent == [] and "ISFDB: 1 titles, by authors with 1 last names.\nNothing was sent." in capsys.readouterr().out
    assert main(["numbers", "--send"]) == 0
    assert sent == [("One", "Doe")] and "1 books have a suggested number. Answer yes or no" in capsys.readouterr().out


def test_descriptions_sends_nothing_unless_told_to_and_never_many(shelf, monkeypatch, capsys):
    with closing(db.connect(db.DATABASE_PATH)) as con, con:
        person = add_row(con, "person", name="Doe, Ann")
        for number in range(60):
            work = add_work(con, f"Harbor {number}")
            add_copy(con, work_id=work, path=f"h{number}.epub")
            add_row(con, "work_author", work_id=work, person_id=person, position=1)
    sent = []
    monkeypatch.setattr(descriptions, "service", lambda: lambda *asked: sent.append(asked) or [])
    assert main(["descriptions"]) == 0
    assert sent == [] and "60 books have no description" in capsys.readouterr().out
    assert main(["descriptions", "--send", "--books", "500"]) == 0
    assert len(sent) == 50 and sent[0][1] == "Doe" and "0 descriptions found." in capsys.readouterr().out


def test_profiles_sends_nothing_unless_told_to(monkeypatch, tmp_path, capsys, profile):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")
    db.migrate(db.DATABASE_PATH)
    with closing(db.connect(db.DATABASE_PATH)) as con, con:
        for title in ("One", "Two", "Three"):
            add_copy(con, work_id=add_work(con, title), path=f"{title}.epub")
    connected = []

    class Pretend:
        def complete(self, system, user, schema):
            return llm.Reply(json.dumps(profile), llm.Usage(1000, 100))

    def connect(*args, **options):
        connected.append((args, options))
        return Pretend()
    monkeypatch.setattr(llm, "connect", connect)
    monkeypatch.setattr(api_keys, "get", lambda provider: "synthetic-key")
    assert main(["profiles"]) == 0
    assert connected == []
    assert "3 books have no profile yet." in (out := capsys.readouterr().out) and "Nothing was sent." in out
    assert main(["profiles", "--send", "--books", "2"]) == 0
    assert connected[0][1]["reasoning_effort"] == "none"  # thinking would be billed as well
    assert "2 profiles made." in capsys.readouterr().out
    assert main(["profiles", "--send"]) == 0
    assert "1 profiles made." in capsys.readouterr().out
    assert main(["profiles", "--send"]) == 0
    assert len(connected) == 2  # nothing left to ask


@pytest.fixture
def shelf(monkeypatch, tmp_path):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")
    db.migrate(db.DATABASE_PATH)
    with closing(db.connect(db.DATABASE_PATH)) as con, con:
        for number, title in enumerate(("Plumwick", "The Quillet", "Zarrow", "Zarrow")):
            add_copy(con, work_id=add_work(con, title, title_key=title_key(title)), path=f"{number}.epub")


def test_only_the_named_books_are_asked_about(shelf, monkeypatch, capsys, profile):
    asked = []

    class Pretend:
        def complete(self, system, user, schema):
            asked.append(user)
            return llm.Reply(json.dumps(profile), llm.Usage(1000, 100))
    monkeypatch.setattr(llm, "connect", lambda *args, **options: Pretend())
    monkeypatch.setattr(api_keys, "get", lambda provider: "synthetic-key")
    assert main(["profiles", "--send", "--title", "quillet", "--title", "The Quillet"]) == 0
    assert len(asked) == 1 and "The Quillet" in asked[0]


@pytest.mark.parametrize(("title", "count"), [("Fennimore", "No"), ("Zarrow", "2")])
def test_a_title_that_isnt_one_book_sends_nothing(shelf, monkeypatch, capsys, title, count):
    monkeypatch.setattr(llm, "connect", lambda *args, **options: pytest.fail("connected"))
    assert main(["profiles", "--send", "--title", "Plumwick", "--title", title]) == 1
    assert f"{count} books without a profile are called \"{title}\"" in capsys.readouterr().err


@pytest.mark.parametrize("number", ["0", "-1", "ten"])
def test_a_wrong_number_of_books_is_refused(number):
    with pytest.raises(SystemExit):
        main(["profiles", "--books", number])


def test_unknown_command_is_an_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["no-such-command"])
    assert stopped.value.code == 2
