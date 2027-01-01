"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import json

import pytest
from builders import add_row, add_work

from epub_recommender import answers, profiles
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import Llm
from epub_recommender.errors import AppError


@pytest.fixture
def search(con):
    return add_row(con, "search", request="a tale", interpretation="{}")


@pytest.fixture
def work(con, profile):
    profile["scores"]["violence"]["value"], profile["scores"]["pacing"]["value"] = 2, 3
    work = add_work(con, "Plumwick")
    add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION, data=json.dumps(profile))
    add_row(con, "work_author", work_id=work, person_id=add_row(con, "person", name="Doe, Ann"), position=1)
    return work


@pytest.fixture
def saved(con):
    return lambda: [tuple(row) for row in con.execute("SELECT trait, wants, level, given FROM feedback_reason ORDER BY id")]


def test_only_reasons_that_fit_the_book_are_offered(con, work):
    offered = answers.offered(con, work)
    assert offered["less:violence"].label == "too violent" and offered["more:violence"].label == "not violent enough"
    assert "less:humor_level" not in offered and "more:pacing" not in offered  # there is none of it, or all there can be
    assert "less:humor_style:none" not in offered
    assert offered["less:author:Doe, Ann"].label == "not this author: Doe, Ann"
    assert answers.offered(con, add_work(con, "Quillet")) == {}


def test_every_reason_a_profile_allows_has_words_and_fits_in_the_question(con, work, profile):
    full = profile | {"genre_secondary": ["horror", "crime"], "tone": list(profiles.TONES[:3]), "style": list(profiles.STYLES[:3]),
                      "humor_style": ["dark", "gentle"], "content_warnings": list(profiles.WARNINGS[:6]), "length": "long"}
    for score in full["scores"].values():
        score["value"] = 1
    con.execute("UPDATE profile SET data = ?", (json.dumps(full),))
    offered = answers.offered(con, work)
    assert all(reason.label for reason in offered.values()) and len(offered) <= answers.MOST_REASONS


def test_an_answer_is_kept_with_its_reasons_and_the_readers_choice(con, search, work, saved):
    answers.give(con, search, work, Llm(), ["less:violence", "less:tone:cozy"], carry_forward=False)
    assert saved() == [("violence", "less", 2, "tapped"), ("tone:cozy", "less", None, "tapped")]
    assert con.execute("SELECT carry_forward FROM feedback").fetchone()[0] == 0


@pytest.mark.parametrize("wrong", [{"codes": ["less:humor_level"]}, {"codes": ["less:violence; DROP"]}, {"outcome": "maybe"},
                                   {"words": "x" * (answers.LONGEST_WORDS + 1)}])
def test_an_answer_that_doesnt_belong_to_the_book_is_refused(con, search, work, wrong):
    with pytest.raises(AppError):
        answers.give(con, search, work, Llm(), **wrong)
    assert con.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0


def test_a_book_is_answered_once_in_a_search_until_that_is_undone(con, search, work):
    first = answers.give(con, search, work, Llm())
    with pytest.raises(AppError, match="Undo that first"):
        answers.give(con, search, work, Llm())
    answers.undo(con, first.id)
    answers.give(con, search, work, Llm())


def test_typed_words_are_matched_to_the_same_reasons(con, search, work, saved):
    asked = []

    def ask(question):
        asked.append(question)
        numbers = {label: number for number, label in (line.split(". ", 1) for line in question.split("Reasons:\n")[1].split("\n"))}
        return Answer({"reasons": [numbers["too violent"], numbers["too fast"], numbers["not this author"], "50"]}, Usage(100, 10))
    given = answers.give(con, search, work, Llm(), ["less:violence"], words=" so much blood ", ask=ask)
    assert given.problem == "" and sorted(saved()) == [
        ("author:Doe, Ann", "less", None, "typed"), ("pacing", "less", 3, "typed"), ("violence", "less", 2, "tapped")]
    assert "Plumwick" in asked[0] and "so much blood" in asked[0] and "Doe" not in asked[0]
    assert [tuple(row) for row in con.execute("SELECT purpose, tokens_in FROM cost_log")] == [("reason", 100)]


def test_the_words_and_tapped_reasons_are_kept_when_the_ai_cant_be_reached(con, search, work, saved):
    def ask(question):
        raise LLMError("No connection.")
    given = answers.give(con, search, work, Llm(), ["less:violence"], words="so much blood", ask=ask)
    assert "weren't used. No connection." in given.problem and len(saved()) == 1
    assert con.execute("SELECT typed_reason FROM feedback").fetchone()[0] == "so much blood"


def test_words_that_match_nothing_only_remove_the_book(con, search, work, saved):
    given = answers.give(con, search, work, Llm(), words="ugly cover", ask=lambda _: Answer({"reasons": []}, Usage(100, 10)))
    assert "nothing to score" in given.problem and saved() == []
    assert answers.gone(con, search) == {work}


def test_nothing_is_asked_when_the_monthly_limit_is_reached(con, search, work):
    given = answers.give(con, search, work, Llm(monthly_budget_usd=0), words="so much blood", ask=lambda _: pytest.fail("asked"))
    assert "limit of $0.00 is used up" in given.problem
