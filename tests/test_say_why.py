"""Saying why after "Life is too short" outside a search (TRK-5). The fixtures are those of the other pages."""
# ruff: noqa: F811 (pytest finds a fixture by the name of an argument)
import json
import shutil
import sqlite3
from contextlib import closing

import pytest
from builders import add_row
from test_pages import add, app, con, reading, trial, undo, violent  # noqa: F401

from epub_recommender import db, export, history, profiles

BUTTON = "Say why"


@pytest.fixture
def give_up(app):
    def give_up(work, **more):
        return app.post(f"/books/{work}/status", status="didnt_finish", **more).json
    return give_up


def test_giving_up_offers_to_say_why_and_teaches_nothing_by_itself(app, violent, give_up):
    done = give_up(violent[0])
    assert BUTTON in done["more"] and f'data-open="/books/{violent[0]}/why"' in done["more"]
    assert "Nothing yet" in app.get("/learned").text
    assert app.titles(app.search()) == ["Zarrow", "Quillet"]


def test_the_panel_has_the_reasons_of_the_book_and_no_choice_about_a_search(app, violent, give_up):
    give_up(violent[0])
    panel = app.get(f"/books/{violent[0]}/why").text
    assert "Why doesn't it fit?" in panel and "Too violent" in panel and "goes to OpenAI" in panel
    assert "Saving your answer…" in panel and "your picks" not in panel
    assert 'name="outcome"' not in panel and 'name="remember"' not in panel


def test_a_reason_counts_in_the_next_search_and_undo_takes_back_only_the_reason(app, violent, give_up, con):
    give_up(violent[0])
    done = app.post(f"/books/{violent[0]}/why", codes=["less:violence"]).json
    assert "Your next searches take it into account" in done["message"]
    assert app.titles(app.search()) == ["Quillet", "Zarrow"]
    page = app.get("/learned").text
    assert "Too violent" in page and "Harbor" in page
    undo(app, done)
    assert app.titles(app.search("another tale")) == ["Zarrow", "Quillet"] and "Nothing yet" in app.get("/learned").text
    assert reading(con, violent[0]).status == "didnt_finish"


def test_typed_words_are_matched_to_the_same_reasons(app, violent, give_up):
    give_up(violent[0])
    app.meant = "too violent"
    assert "take it into account" in app.post(f"/books/{violent[0]}/why", words="So much blood!").json["message"]
    assert "So much blood!" in app.sent and "Too violent" in app.get("/learned").text


def test_words_the_ai_couldnt_read_are_kept_and_nothing_is_promised(app, violent, give_up, con):
    give_up(violent[0])
    app.broken = True
    message = app.post(f"/books/{violent[0]}/why", words="So much blood!").json["message"]
    assert message.startswith("Your words are saved, but they weren't used.") and "next searches" not in message
    assert con.execute("SELECT typed_reason FROM feedback").fetchone()[0] == "So much blood!"


@pytest.mark.parametrize("sent, problem", [({}, "Tap a reason"), ({"words": "  "}, "Tap a reason"),
                                           ({"codes": ["less:politics"]}, "can have"), ({"codes": [7]}, "understand")])
def test_an_empty_or_strange_answer_is_refused(app, violent, give_up, con, sent, problem):
    give_up(violent[0])
    answer = app.post(f"/books/{violent[0]}/why", **sent)
    assert answer.status_code == 400 and problem in answer.json["error"]
    assert con.execute("SELECT 1 FROM feedback").fetchone() is None


def test_a_book_that_isnt_given_up_on_has_no_such_answer(app, violent, give_up):
    undo(app, give_up(violent[0]))
    answer = app.post(f"/books/{violent[0]}/why", codes=["less:violence"])
    assert answer.status_code == 400 and "isn't marked" in answer.json["error"]


def test_it_isnt_offered_without_reasons_to_choose_from_in_a_search_or_for_a_book_that_was_read(app, violent, add, give_up, con):
    assert "more" not in give_up(add("Plumwick", profile_changes=None))
    app.search()
    assert "more" not in give_up(violent[0], search=1)
    for status in ("read", "reading"):
        history.change(con, violent[1], status, history.date.today())
    assert "more" not in give_up(violent[1])


def test_the_export_has_it_without_a_request(app, violent, give_up, con, tmp_path):
    give_up(violent[0])
    app.post(f"/books/{violent[0]}/why", codes=["less:violence"])
    export.save(con, tmp_path / "out")
    text = (tmp_path / "out" / "why_it_didnt_fit.csv").read_text(encoding="utf-8-sig")
    assert "Harbor,Ann Doe,,life is too short,too violent" in text


def test_a_book_read_elsewhere_can_still_be_removed_and_put_back(app, give_up, con, profile):
    app.post("/elsewhere", title="Ottermere", author="Bo Roe", status="reading")
    work = con.execute("SELECT id FROM work").fetchone()[0]
    with con:
        add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION, data=json.dumps(profile))
    give_up(work)
    app.post(f"/books/{work}/why", codes=["less:genre:cozy fantasy"])
    before = [tuple(row) for table in ("feedback", "feedback_reason") for row in con.execute(f"SELECT * FROM {table}")]
    assert len(before) == 2
    done = app.post(f"/books/{work}/remove").json
    assert con.execute("SELECT 1 FROM feedback UNION SELECT 1 FROM feedback_reason").fetchone() is None
    undo(app, done)
    assert [tuple(row) for table in ("feedback", "feedback_reason") for row in con.execute(f"SELECT * FROM {table}")] == before


def test_answers_from_before_the_change_are_kept_as_they_were(tmp_path):
    older = tmp_path / "older"
    older.mkdir()
    for file in sorted(db.MIGRATIONS.glob("*.sql"))[:19]:
        shutil.copy(file, older)
    path = tmp_path / "old.db"
    db.migrate(path, older)

    def rows(con):
        return [tuple(row) for table in ("feedback", "feedback_reason") for row in con.execute(f"SELECT * FROM {table} ORDER BY id")]
    with closing(db.connect(path)) as con:
        with con:
            work = add_row(con, "work", title="Harbor", title_source="manual", title_key="harbor")
            search = add_row(con, "search", request="a tale", interpretation="{}")
            for number, undone in ((3, None), (8, "2001-02-03T00:00:00Z")):
                add_row(con, "feedback", id=number, search_id=search, work_id=work, outcome="not_today", typed_reason="Hm",
                        undone_at=undone)
                add_row(con, "feedback_reason", id=number * 2, feedback_id=number, trait="violence", wants="less", level=2, given="tapped")
        before = rows(con)
    db.migrate(path)
    with closing(db.connect(path)) as con:
        assert rows(con) == before and len(before) == 4
        assert con.execute("PRAGMA foreign_key_check").fetchone() is None
        with con:
            assert add_row(con, "feedback", work_id=work, outcome="never") == 9
        with pytest.raises(sqlite3.IntegrityError):  # only giving up on a book can be said outside a search
            add_row(con, "feedback", work_id=work, outcome="not_today")
        with con:
            con.execute("DELETE FROM feedback WHERE id = 3")
        assert con.execute("SELECT count(*) FROM feedback_reason").fetchone()[0] == 1


@pytest.mark.parametrize("status", ["unread", "tbr"])
def test_a_reason_goes_with_the_status_and_undo_brings_back_both(app, violent, give_up, status):
    give_up(violent[0])
    app.post(f"/books/{violent[0]}/why", codes=["less:violence"])
    done = app.post(f"/books/{violent[0]}/status", status=status).json
    assert "Nothing yet" in app.get("/learned").text
    assert app.titles(app.search())[0] != "Quillet"
    undo(app, done)
    assert "Too violent" in app.get("/learned").text and app.titles(app.search("another tale")) == ["Quillet", "Zarrow"]


@pytest.mark.parametrize("outcome, stays", [("not_today", True), ("never", False)])
def test_a_reason_from_a_search_stays_unless_it_was_why_the_reader_gave_up(app, violent, outcome, stays):
    app.post(f"{app.search()}/books/{violent[0]}/answer", codes=["less:violence"], outcome=outcome)
    assert "Too violent" in app.get("/learned").text
    for status in ("reading", "unread"):
        app.post(f"/books/{violent[0]}/status", status=status)
    if outcome == "never":  # the first one only took back that it was started
        app.post(f"/books/{violent[0]}/status", status="unread")
    assert ("Too violent" in app.get("/learned").text) is stays
