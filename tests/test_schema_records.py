"""Rules the database keeps for profiles, feedback, costs and decisions."""
import sqlite3

import pytest
from builders import add_row, add_work


@pytest.fixture
def ids(con):
    return {"work_id": add_work(con), "search_id": add_row(con, "search", request="something funny", interpretation="{}")}


def test_a_doesnt_fit_answer_keeps_everything_needed_later(con, ids):
    answer = add_row(con, "feedback", **ids, outcome="not_today", typed_reason="too much blood")
    add_row(con, "feedback_reason", feedback_id=answer, trait="violence", wants="less", level=3, given="typed")
    row = con.execute("""SELECT s.request, s.interpretation, f.work_id, f.typed_reason, f.carry_forward, f.undone_at,
                                r.trait, r.wants, r.level, f.created_at IS NOT NULL
                         FROM feedback f JOIN search s ON s.id = f.search_id
                         JOIN feedback_reason r ON r.feedback_id = f.id""").fetchone()
    assert tuple(row) == ("something funny", "{}", ids["work_id"], "too much blood", 1, None, "violence", "less", 3, 1)


def test_typed_words_are_kept_without_any_matched_reason(con, ids):
    add_row(con, "feedback", **ids, outcome="never", typed_reason="just no", carry_forward=0)
    assert con.execute("SELECT count(*) FROM feedback").fetchone()[0] == 1


def test_a_replacement_pick_points_to_the_one_it_replaced(con, ids):
    first = add_row(con, "event_log", kind="shown", **ids, position=1, scoring_version="1")
    add_row(con, "event_log", kind="shown", **ids, position=1, scoring_version="1", replaces_id=first)
    assert con.execute("SELECT max(replaces_id) FROM event_log").fetchone()[0] == first


@pytest.mark.parametrize(("table", "values"), [
    ("feedback", {"outcome": "maybe"}),
    ("feedback", {"outcome": "never", "carry_forward": 2}),
    ("event_log", {"kind": "shown", "position": 1}),  # without its scoring version it can't be compared later
    ("event_log", {"kind": "undo", "detail": "not json"}),
])
def test_feedback_and_events_that_break_a_rule_are_refused(con, ids, table, values):
    with pytest.raises(sqlite3.IntegrityError):
        add_row(con, table, **ids, **values)


@pytest.mark.parametrize("change", [{"wants": "none"}, {"level": 4}, {"given": "guessed"}, {"trait": ""}, {"feedback_id": 99}])
def test_reasons_that_break_a_rule_are_refused(con, ids, change):
    answer = add_row(con, "feedback", **ids, outcome="not_today")
    reason = {"feedback_id": answer, "trait": "humor", "wants": "more", "level": 1, "given": "tapped"}
    add_row(con, "feedback_reason", **reason)
    with pytest.raises(sqlite3.IntegrityError):
        add_row(con, "feedback_reason", **reason | {"trait": "pace"} | change)
    with pytest.raises(sqlite3.IntegrityError):  # the same reason twice in one answer would count double
        add_row(con, "feedback_reason", **reason)


def test_a_match_decision_has_one_answer_per_pair(con):
    pair = {"author_key": "ana doe", "one_title": "quiet lake", "other_title": "quiet lakes"}
    add_row(con, "match_decision", **pair, same_book=1)
    with pytest.raises(sqlite3.IntegrityError):
        add_row(con, "match_decision", **pair, same_book=0)
    with pytest.raises(sqlite3.IntegrityError):  # the same pair the other way round
        add_row(con, "match_decision", author_key="ana doe", one_title="quiet lakes", other_title="quiet lake", same_book=0)
    add_row(con, "match_decision", author_key="ana doe", one_title="quiet lake", other_title="quiet lake", same_book=0)


@pytest.mark.parametrize("change", [{"data": "not json"}, {"confidence": 1.5}, {"work_id": 99}])
def test_profiles_that_break_a_rule_are_refused(con, change):
    good = {"work_id": add_work(con), "data": "{}", "model": "m", "prompt_version": "1", "confidence": 0.4}
    add_row(con, "profile", **good)
    with pytest.raises(sqlite3.IntegrityError):
        add_row(con, "profile", **good | change)
