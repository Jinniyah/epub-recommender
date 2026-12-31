"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import hashlib
import json
from dataclasses import replace

import pytest
from builders import add_row, add_work

from epub_recommender import rerank
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import Llm
from epub_recommender.errors import AppError
from epub_recommender.ranking import Pick, disliked
from epub_recommender.rerank import reorder
from epub_recommender.tastes import Adjustment

AI = Llm()
PINNED = {"1": "05a80021e93e57ac"}


def ranked(*works):
    return [Pick(work, 10 - place, ["you like whimsical"], []) for place, work in enumerate(works)]


def order(picks):
    return [pick.work_id for pick in picks]


@pytest.fixture
def pretend(con, profile):
    """A pretend AI, with `ask` to put works in order with it."""
    class Pretend:
        def __init__(self):
            self.asked, self.answer, self.error = [], ["2", "1"], None

        def __call__(self, question):
            self.asked.append(question)
            if self.error:
                raise self.error
            return Answer({"best_first": self.answer}, Usage(5000, 50))

        def ask(self, works, search=None, settings=AI):
            self.search = search or add_row(con, "search", request="a tale", interpretation='{"parser": "0"}')
            return rerank.best_first(con, self.search, "a tale", ranked(*works), dict.fromkeys(works, profile), self, settings)
    return Pretend()


def costs(con):
    return [tuple(row) for row in con.execute("SELECT purpose, tokens_in FROM cost_log")]


def test_a_changed_question_needs_a_new_version():
    question = rerank.PROMPT + json.dumps(rerank.SCHEMA, sort_keys=True) + "".join(rerank.FACTS)
    assert PINNED[rerank.VERSION] == hashlib.sha256(question.encode()).hexdigest()[:16]


def test_it_is_off_unless_the_reader_turns_it_on():
    assert Llm().rerank is False


def test_the_order_is_saved_with_the_search_and_paid_for_once(con, pretend):
    works = [add_work(con, "Harbor"), add_work(con, "Lantern")]
    assert pretend.ask(works) == works[::-1]
    assert pretend.ask(works, pretend.search, replace(AI, monthly_budget_usd=0.0)) == works[::-1]
    assert len(pretend.asked) == 1 and costs(con) == [("rerank", 5000)]
    assert con.execute("SELECT interpretation->>'parser' FROM search").fetchone()[0] == "0"  # the rest is kept


def test_only_the_request_and_facts_about_the_books_are_sent(con, pretend):
    work = add_work(con, "Harbor", order_code="QZ")
    add_row(con, "reading_event", work_id=work, kind="finished", date="2001-02-03", rating=1.5, source="manual")
    pretend.answer = ["1"]
    pretend.ask([work])
    first, _, book = pretend.asked[0].split("\n")
    assert first == 'Request: "a tale"'
    assert set(json.loads(book)) == {"number", "title", "author", "scores", *rerank.FACTS}
    assert not any(private in pretend.asked[0] for private in ("2001", "1.5", "whimsical", "QZ"))


def test_only_the_best_matches_are_sent(con, pretend):
    works = [add_work(con, f"Harbor {number}") for number in range(rerank.CANDIDATES + 5)]
    pretend.ask(works)
    assert pretend.asked[0].count('"title"') == rerank.CANDIDATES


def test_numbers_that_repeat_or_dont_exist_are_ignored(con, pretend):
    works = [add_work(con, "Harbor"), add_work(con, "Lantern")]
    pretend.answer = ["2", "9", "2"]
    assert pretend.ask(works) == [works[1]]


def test_a_failure_is_explained_paid_for_and_not_saved(con, pretend):
    works = [add_work(con, "Harbor"), add_work(con, "Lantern")]
    pretend.error = LLMError("Unusable.", Usage(4000, 400))
    with pytest.raises(AppError, match="didn't reorder"):
        pretend.ask(works)
    assert costs(con) == [("rerank", 4000)]
    pretend.error = None
    assert pretend.ask(works, pretend.search) == works[::-1]


def test_nothing_is_sent_when_the_monthly_limit_is_reached(con, pretend):
    with pytest.raises(AppError, match="limit"):
        pretend.ask([add_work(con, "Harbor")], settings=replace(AI, monthly_budget_usd=0.001))
    assert pretend.asked == []


def test_the_ais_choices_come_first_and_the_others_keep_their_order():
    picks = reorder(ranked(1, 2, 3, 4), [4, 99, 2])
    assert order(picks) == [4, 2, 1, 3]
    assert picks[0].why == ["you like whimsical"]  # still from the scoring


def test_a_disliked_book_never_moves_up_but_can_move_down():
    assert order(reorder(ranked(1, 2, 3, 4), [4, 3, 2, 1], {3, 4})) == [2, 1, 3, 4]
    assert order(reorder(ranked(1, 2, 3, 4), [4, 3, 2], {1})) == [4, 3, 2, 1]


def test_every_book_stays_even_if_all_are_disliked():
    assert order(reorder(ranked(1, 2, 3), [3, 2, 1], {1, 2, 3})) == [1, 2, 3]


def test_a_turn_off_makes_a_book_disliked_unless_the_request_asks_for_it(profile, silent):
    profile["scores"]["politics"]["value"] = 3
    turn_off = Adjustment("politics", ("politics",), "less")
    wish = {"scale": "politics", "lowest": 2, "highest": 3, "importance": "main wish"}
    assert disliked({1: profile}, silent, [turn_off]) == {1}
    assert disliked({1: profile}, silent | {"scales": [wish]}, [turn_off]) == set()
    assert disliked({1: profile}, silent, [turn_off._replace(wants="more")]) == set()
