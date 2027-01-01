"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import threading
from contextlib import closing
from dataclasses import replace

import pytest

from epub_recommender import db, enrich, spending
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import Llm
from epub_recommender.errors import AppError

MODEL = spending.model_for(Llm())
MOST = MODEL.cost(MODEL.most("", "{}", "a tale"))
ONE_FITS = replace(Llm(), monthly_budget_usd=1.5 * MOST)


def ask(con, send, settings=ONE_FITS):
    return spending.ask(con, "parse", settings, send, "", {}, "a tale")


@pytest.fixture
def on_its_way(con, tmp_path):
    """A question that is still waiting for its answer, in another thread. Call it to let the answer come."""
    sent, come, problems = threading.Event(), threading.Event(), []

    def send(_question):
        sent.set()
        assert come.wait(20)
        if problems:
            raise problems[0]
        return Answer({}, Usage(10, 10))

    def request():
        with closing(db.connect(tmp_path / "library.db")) as own:
            try:
                ask(own, send)
            except LLMError:
                pass

    thread = threading.Thread(target=request)
    thread.start()
    assert sent.wait(20)

    def answer(problem=None):
        problems.extend([problem] * bool(problem))
        come.set()
        thread.join(20)
        assert not thread.is_alive()
    yield answer
    come.set()
    thread.join(20)


def test_two_questions_at_once_never_pass_the_limit_together(con, on_its_way):
    """The second one doesn't wait for the answer to the first: it's refused right away."""
    asked = []
    with pytest.raises(AppError, match="limit.*still work"):
        ask(con, asked.append)
    assert not asked and spending.this_month(con) == 0
    on_its_way()
    assert ask(con, lambda _question: Answer({}, Usage(10, 10))).usage == Usage(10, 10)  # the first one cost little
    assert spending.left(con, ONE_FITS) == pytest.approx(1.5 * MOST - 2 * MODEL.cost(Usage(10, 10)))


def test_two_questions_at_once_are_fine_if_both_fit(con, on_its_way):
    assert ask(con, lambda _question: Answer({}, Usage(10, 10)), replace(Llm(), monthly_budget_usd=2.5 * MOST))


def test_describing_a_book_counts_what_is_on_its_way_too(con, on_its_way):
    with pytest.raises(AppError, match="limit"):
        enrich.run(con, [enrich.Book(1, "Harbor")], lambda _details: pytest.fail("sent"), ONE_FITS, lambda _done, _total: None)


@pytest.mark.parametrize(("error", "cost"), [
    (LLMError("Unusable.", Usage(10, 10)), MODEL.cost(Usage(10, 10))), (LLMError("Connection lost.", may_be_billed=True), MOST)])
def test_after_an_error_only_what_it_cost_is_gone(con, on_its_way, error, cost):
    on_its_way(error)
    assert spending.left(con, ONE_FITS) == pytest.approx(1.5 * MOST - cost)
