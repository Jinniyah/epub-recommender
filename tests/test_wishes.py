"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import hashlib
import json
from dataclasses import replace

import jsonschema
import pytest

from epub_recommender import profiles, spending, wishes
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import Llm
from epub_recommender.errors import AppError
from epub_recommender.wishes import tidy

AI = Llm()
PINNED = {"1": "6b527b78726073b4"}


@pytest.fixture
def silent():
    """The wishes in a request that asks for nothing."""
    empty = {"array": list, "boolean": bool, "string": lambda: wishes.NOT_SAID}
    return {name: empty[field["type"]]() for name, field in wishes.SCHEMA["properties"].items()}


@pytest.fixture
def pretend(silent):
    class Pretend:
        def __init__(self):
            self.asked, self.error = [], None

        def __call__(self, request):
            self.asked.append(request)
            if self.error:
                raise self.error
            return Answer(silent | {"genres": ["cozy fantasy"]}, Usage(2000, 200))
    return Pretend()


def scale(name="politics", lowest=0, highest=1, importance="main wish"):
    return {"scale": name, "lowest": lowest, "highest": highest, "importance": importance}


def costs(con):
    return con.execute("SELECT purpose, tokens_in, tokens_out FROM cost_log").fetchall()


def test_a_changed_question_needs_a_new_version():
    """Remembered requests are asked again only when VERSION changes. Add the new version and its fingerprint here."""
    question = wishes.PROMPT + json.dumps(wishes.SCHEMA, sort_keys=True)
    assert PINNED[wishes.VERSION] == hashlib.sha256(question.encode()).hexdigest()[:16]


def test_a_search_is_saved_with_its_wishes_and_its_cost(con, pretend):
    search = wishes.start(con, "  a cozy\n fantasy ", pretend, AI)
    assert pretend.asked == ["a cozy fantasy"]
    [saved] = con.execute("SELECT * FROM search").fetchall()
    assert (saved["id"], saved["request"]) == (search.id, "a cozy fantasy")
    assert json.loads(saved["interpretation"])["wishes"] == search.wishes
    assert search.wishes["genres"] == ["cozy fantasy"]
    assert [tuple(row) for row in costs(con)] == [("parse", 2000, 200)]


def test_the_same_request_is_only_paid_for_once(con, pretend):
    first = wishes.start(con, "A cozy fantasy", pretend, AI)
    again = wishes.start(con, "a cozy  fantasy", pretend, replace(AI, monthly_budget_usd=0.0))
    assert len(pretend.asked) == 1
    assert again.id != first.id and again.wishes == first.wishes  # still two searches


def test_a_request_understood_by_an_older_version_is_asked_again(con, pretend, monkeypatch):
    wishes.start(con, "a cozy fantasy", pretend, AI)
    monkeypatch.setattr(wishes, "VERSION", "next")
    wishes.start(con, "a cozy fantasy", pretend, AI)
    assert len(pretend.asked) == 2


@pytest.mark.parametrize("request_text", ["", " \n ", "x" * 501])
def test_an_empty_or_endless_request_is_refused_before_asking(con, pretend, request_text):
    with pytest.raises(AppError):
        wishes.start(con, request_text, pretend, AI)
    assert pretend.asked == []


def test_nothing_is_asked_when_the_monthly_limit_is_reached(con, pretend):
    with pytest.raises(AppError, match="limit"):
        wishes.start(con, "a cozy fantasy", pretend, replace(AI, monthly_budget_usd=0.001))
    assert pretend.asked == []


@pytest.mark.parametrize(("error", "tokens_out"), [
    (LLMError("Unusable.", Usage(4000, 400)), 400),
    (LLMError("Connection lost.", may_be_billed=True), spending.model_for(AI).most("").tokens_out),
])
def test_a_failed_question_is_paid_for_but_not_remembered(con, pretend, error, tokens_out):
    pretend.error = error
    with pytest.raises(AppError, match="couldn't be understood"):
        wishes.start(con, "a cozy fantasy", pretend, AI)
    assert costs(con)[0]["tokens_out"] == tokens_out
    assert con.execute("SELECT count(*) FROM search").fetchone()[0] == 0


@pytest.mark.parametrize("change", [
    {"genres": ["plumwickian"]}, {"format": "stone tablet"}, {"delete": "everything"}, {"scales": [scale("spice")]},
    {"scales": [scale(highest=4)]}, {"endings": ["unknown"]}, {"subjects": ["not nonfiction"]},
])
def test_wishes_outside_the_lists_are_refused(silent, change):
    jsonschema.validate(silent, wishes.SCHEMA)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(silent | change, wishes.SCHEMA)


def test_every_wish_can_be_compared_with_a_profile():
    """A value the profiles never use would never find a book."""
    allowed, profile = wishes.SCHEMA["properties"], profiles.SCHEMA["properties"]
    pairs = {"tones": "tone", "not_tones": "tone", "styles": "style", "not_styles": "style", "genres": "genre_secondary",
             "not_genres": "genre_secondary", "humor_styles": "humor_style", "not_humor_styles": "humor_style",
             "avoid": "content_warnings"}
    for wish, field in pairs.items():
        assert set(allowed[wish]["items"]["enum"]) <= set(profile[field]["items"]["enum"])
    for wish, field in {"worlds": "world", "eras": "era", "endings": "ending", "audiences": "audience",
                        "lengths": "length"}.items():
        assert set(allowed[wish]["items"]["enum"]) <= set(profile[field]["enum"])
    assert set(allowed["scales"]["items"]["properties"]["scale"]["enum"]) == set(profile["scores"]["properties"])


def test_what_the_reader_doesnt_want_wins_over_what_they_want(silent):
    clean = tidy(silent | {"genres": ["horror", "mystery", "mystery"], "not_genres": ["horror"]})
    assert (clean["genres"], clean["not_genres"]) == (["mystery"], ["horror"])


def test_scale_wishes_are_put_in_order(silent):
    clean = tidy(silent | {"scales": [scale(lowest=2, highest=0), scale(lowest=3, highest=3), scale("violence", 0, 3)]})
    assert clean["scales"] == [scale(lowest=0, highest=2)]
