"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import json
import threading
from dataclasses import replace

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import enrich, profiles, spending
from epub_recommender.common.llm import MOST_CALLS, Answer, LLMError, Usage
from epub_recommender.config import Llm
from epub_recommender.errors import AppError

AI = Llm()


@pytest.fixture
def shelf(con):
    """A function that adds owned books and returns their IDs."""
    def add(*titles):
        with con:
            works = [add_work(con, title) for title in titles]
            for work in works:
                add_copy(con, work_id=work, path=f"{work}.epub")
        return works
    return add


@pytest.fixture
def pretend(profile):
    """An AI that remembers what it was asked. Titles in `faults` get that error instead of a profile."""
    class Pretend:
        def __init__(self):
            self.asked, self.faults = [], {}

        def __call__(self, details):
            self.asked.append(details)
            for title, error in self.faults.items():
                if f'"{title}"' in details:
                    raise error
            return Answer(profile, Usage(3000, 400))
    return Pretend()


def run(con, ask, settings=AI, books=None):
    return enrich.run(con, enrich.pending(con) if books is None else books, ask, settings, lambda done, total: None)


def count(con, table):
    return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_every_owned_book_gets_a_profile_with_its_cost(con, shelf, pretend):
    works = shelf(*(f"Harbor {number}" for number in range(20)))
    assert run(con, pretend) == 0
    saved = con.execute("SELECT * FROM profile").fetchall()
    assert sorted(row["work_id"] for row in saved) == works
    assert (saved[0]["model"], saved[0]["prompt_version"], saved[0]["confidence"]) == (AI.model, profiles.VERSION, 0.9)
    assert json.loads(saved[0]["data"])["genre_primary"] == "cozy fantasy"
    costs = con.execute("SELECT purpose, tokens_in, tokens_out, cost_usd FROM cost_log").fetchall()
    assert len(costs) == 20
    assert tuple(costs[0])[:3] == ("profile", 3000, 400) and costs[0]["cost_usd"] == pytest.approx(0.000575)


def test_a_finished_book_is_never_asked_about_again(con, shelf, pretend):
    shelf("Harbor", "Lantern")
    run(con, pretend)
    run(con, pretend)
    assert len(pretend.asked) == 2


def test_a_profile_from_an_older_question_is_made_again(con, shelf, pretend):
    [work] = shelf("Harbor")
    with con:
        add_row(con, "profile", work_id=work, data="{}", model="m", prompt_version="older")
    assert [book.work_id for book in enrich.pending(con)] == [work]


def test_a_book_without_a_present_copy_is_left_out(con):
    with con:
        add_copy(con, work_id=add_work(con, "Gone Away"), path="1.epub", status="missing")
        add_work(con, "Never Owned")
    assert enrich.pending(con) == []


def test_only_facts_about_the_book_are_sent(con):
    with con:
        series = add_row(con, "series", name="Lantern")
        work = add_work(con, "Harbor", series_id=series, series_number=2)
        for position, name in enumerate(("Roe, Bo", "Doe, Ann"), start=1):
            person = add_row(con, "person", name=name)
            add_row(con, "work_author", work_id=work, person_id=person, position=position)
        add_copy(con, work_id=work, path="secret-folder/1.epub")
        add_row(con, "libib_row", libib_id="1", work_id=work, data=json.dumps({
            "description": "<p>A keeper &amp;<br>a lamp.</p>", "length": "310", "tags": "private tag",
            "notes": "private note", "rating": "99", "completed": "2001-02-03"}))
    [book] = enrich.pending(con)
    assert json.loads(book.details.split("\n", 1)[1]) == {
        "title": "Harbor", "author": "Roe, Bo; Doe, Ann", "series": "Lantern", "number in series": "2", "pages": "310",
        "description": "A keeper & a lamp."}


def test_a_long_blurb_is_cut_and_comes_before_libibs(con):
    with con:
        work = add_work(con, "Harbor")
        add_copy(con, work_id=work, path="1.epub", blurb="b" * 5000)
        add_row(con, "libib_row", libib_id="1", work_id=work, data=json.dumps({"description": "Other", "length": "n/a"}))
    [book] = enrich.pending(con)
    details = json.loads(book.details.split("\n", 1)[1])
    assert details == {"title": "Harbor", "description": "b" * enrich.LONGEST_DESCRIPTION}


def test_the_monthly_limit_is_never_passed(con, shelf, profile):
    """Even when every answer costs the most it can."""
    shelf(*(f"Harbor {number}" for number in range(30)))
    model = spending.model_for(AI)
    settings = replace(AI, monthly_budget_usd=0.10)

    def dearest(details):
        return Answer(profile, model.most(profiles.PROMPT, json.dumps(profiles.SCHEMA), details))
    with pytest.raises(AppError, match=r"limit of \$0.10 is used up"):
        run(con, dearest, settings)
    assert 0 < count(con, "profile") < 30
    assert spending.this_month(con) <= 0.10


def test_nothing_is_asked_when_the_limit_is_zero(con, shelf, pretend):
    shelf("Harbor")
    with pytest.raises(AppError, match="limit"):
        run(con, pretend, replace(AI, monthly_budget_usd=0.0))
    assert pretend.asked == []


def test_only_this_months_spending_counts(con):
    with con:
        for when, cost in (("2001-01-05T00:00:00Z", 5.0), (None, 0.5)):
            values = {"created_at": when} if when else {}
            add_row(con, "cost_log", purpose="parse", provider="openai", model="m", tokens_in=1, tokens_out=1,
                    cost_usd=cost, **values)
    assert spending.this_month(con) == 0.5


def test_one_bad_answer_is_paid_for_and_the_rest_go_on(con, shelf, pretend):
    shelf("Harbor", "Lantern", "Quillet")
    pretend.faults = {"Lantern": LLMError("Unusable.", Usage(6000, 800))}
    assert run(con, pretend) == 1
    assert (count(con, "profile"), count(con, "cost_log")) == (2, 3)
    assert len(enrich.pending(con)) == 1


def test_a_call_that_may_have_been_billed_counts_as_the_most_it_can_be(con, shelf, pretend):
    shelf("Harbor", "Lantern")
    pretend.faults = {"Lantern": LLMError("Connection lost.", may_be_billed=True)}
    run(con, pretend)
    assert con.execute("SELECT max(tokens_out) FROM cost_log").fetchone()[0] == MOST_CALLS * spending.MOST_OUT


def test_the_run_stops_when_the_service_fails_for_every_book(con, shelf, pretend):
    shelf(*(f"Harbor {number}" for number in range(20)))
    pretend.faults = {f"Harbor {number}": LLMError("Key refused.") for number in range(20)}
    with pytest.raises(AppError, match="Key refused. Everything finished so far is saved"):
        run(con, pretend)
    assert len(pretend.asked) == enrich.AT_ONCE


def test_stopping_saves_the_answers_already_on_their_way(con, shelf, pretend, monkeypatch):
    shelf(*(f"Harbor {number}" for number in range(20)))
    real, pressed = enrich.as_completed, threading.Event()

    def interrupted(waiting):
        for number, answer in enumerate(real(waiting)):
            if number == 2 and not pressed.is_set():
                pressed.set()
                raise KeyboardInterrupt
            yield answer
    monkeypatch.setattr(enrich, "as_completed", interrupted)
    with pytest.raises(AppError, match="Stopped"):
        run(con, pretend)
    assert count(con, "profile") == count(con, "cost_log") == len(pretend.asked) == enrich.AT_ONCE
    run(con, pretend)
    assert len(pretend.asked) == 20  # none twice


@pytest.mark.parametrize("settings", [Llm(model="gpt-unknown"), Llm(provider="gemini")])
def test_a_model_without_a_known_price_is_refused(settings):
    with pytest.raises(AppError, match="gpt-6-luna"):
        spending.model_for(settings)


def test_the_estimate_is_below_the_most_it_can_cost(con, shelf):
    shelf("Harbor")
    books = enrich.pending(con)
    most = spending.model_for(AI)
    assert 0 < enrich.estimate(books, AI) < most.cost(most.most(*enrich._sent(books[0])))
