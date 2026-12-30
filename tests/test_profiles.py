import copy
import hashlib
import json

import jsonschema
import pytest

from epub_recommender import profiles
from epub_recommender.common import llm
from epub_recommender.profiles import content_rating, pairing_label, tidy

PINNED = {"3": "d16d7ebf957d8698"}


@pytest.fixture
def profile():
    """A made-up answer for a book where nothing special happens."""
    return {
        "known_book": True, "work_type": "novel", "genre_primary": "cozy fantasy", "genre_secondary": [],
        "audience": "adult", "length": "novel", "story_line": "balanced", "tone": ["cozy"], "style": ["plain"],
        "humor_style": ["none"], "content_warnings": [], "world": "invented world", "era": "timeless / invented",
        "ending": "happy", "nonfiction": {"subject": "not nonfiction", "kind": "not nonfiction", "depth": "not nonfiction"},
        "scores": {scale: {"why": "Made up.", "value": 0} for scale in profiles.SCALES}, "romance_pairing": [],
        "changes_over_time": "", "hook": "A lamp keeper counts lamps.", "dont_recommend": False, "confidence": 0.9}


@pytest.fixture
def scored(profile):
    def run(warnings=(), **scores):
        for scale, value in scores.items():
            profile["scores"][scale]["value"] = value
        return profile | {"content_warnings": list(warnings)}
    return run


def every_part(schema):
    yield schema
    for part in [*schema.get("properties", {}).values(), *([schema["items"]] if "items" in schema else [])]:
        yield from every_part(part)


def test_a_changed_question_needs_a_new_version():
    """Saved profiles count as out of date only when VERSION changes. Add the new version and its fingerprint here."""
    question = profiles.PROMPT + json.dumps(profiles.SCHEMA, sort_keys=True)
    assert PINNED[profiles.VERSION] == hashlib.sha256(question.encode()).hexdigest()[:16]


def test_the_schema_uses_only_what_strict_mode_supports():
    for part in every_part(profiles.SCHEMA):
        assert set(part) <= {"type", "enum", "items", "properties", "required", "additionalProperties"}
        if part["type"] == "object":
            assert part["additionalProperties"] is False and part["required"] == list(part["properties"])


def test_every_scale_has_an_example_for_every_level():
    for scale, levels in profiles.SCALES.items():
        assert len(levels) == 4 and all(": " in level for level in levels), scale


def test_reasons_are_written_before_the_score():
    """The AI writes the fields in order, so it has to think before it scores."""
    for score in profiles.SCHEMA["properties"]["scores"]["properties"].values():
        assert list(score["properties"]) == ["why", "value"]


def test_a_good_answer_is_accepted_and_kept_as_it_is(profile):
    class Service:
        def complete(self, system, user, schema):
            return llm.Reply(json.dumps(profile), llm.Usage(10, 5))
    answer = llm.ask(Service(), profiles.PROMPT, "{}", profiles.SCHEMA)
    assert tidy(answer.data) == profile


@pytest.mark.parametrize("change", [
    {"genre_primary": "plumwickian"}, {"tone": ["cozy", "purple"]}, {"extra": 1}, {"confidence": "high"},
    {"romance_pairing": [{"pairing": "M/F"}]},
])
def test_values_outside_the_lists_are_refused(profile, change):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(profile | change, profiles.SCHEMA)


def test_a_score_above_three_is_refused(scored):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(scored(pacing=4), profiles.SCHEMA)


def test_small_faults_are_repaired_instead_of_asking_again(profile):
    given = profile | {"genre_secondary": ["mystery", "mystery", "crime", "horror"], "hook": "A\x00 lamp\n" + "x" * 300,
                       "confidence": 7}
    before = copy.deepcopy(given)
    clean = tidy(given)
    assert clean["genre_secondary"] == ["mystery", "crime"]
    assert clean["hook"].startswith("A lamp x") and len(clean["hook"]) == profiles.LONGEST_TEXT
    assert clean["confidence"] == 1.0
    assert given == before


@pytest.mark.parametrize("scores,warnings,label,because", [
    ({}, [], "G", []),
    ({"violence": 1}, [], "PG", ["violence 1 of 3"]),
    ({}, ["death of a loved one"], "PG", ["death of a loved one"]),
    ({"violence": 2, "profanity": 1}, [], "PG-13", ["violence 2 of 3"]),
    ({"sexual_content": 1}, ["war"], "PG-13", ["sexual content 1 of 3", "war"]),
    ({"violence": 3, "profanity": 3}, [], "R", ["violence 3 of 3", "profanity 3 of 3"]),
    ({"violence": 2}, ["graphic violence"], "R", ["graphic violence"]),
    ({"sexual_content": 2}, [], "R", ["sexual content 2 of 3"]),
    ({"sexual_content": 3, "violence": 3}, ["gore"], "NC-17", ["sexual content 3 of 3"]),
    ({"politics": 3, "emotional_intensity": 3}, [], "G", []),
])
def test_the_rating_is_the_highest_any_trait_reaches(scored, scores, warnings, label, because):
    assert content_rating(scored(warnings, **scores)) == (label, because)


@pytest.mark.parametrize("romance,confidence,pairs,label", [
    (0, 0.9, [("M/F", "main")], "none"),
    (2, 0.9, [("F/F", "side plot"), ("M/M", "main")], "M/M, F/F (side plot)"),
    (1, 0.9, [], "unknown"),
    (1, 0.9, [("unknown", "side plot")], "unknown"),
    (3, 0.3, [("M/F", "main")], "unknown"),
])
def test_the_romance_pairing_is_shown_as_far_as_it_is_known(scored, romance, confidence, pairs, label):
    answer = scored(romance=romance) | {"confidence": confidence, "romance_pairing": [
        {"pairing": pairing, "role": role} for pairing, role in pairs]}
    assert pairing_label(tidy(answer)) == label
