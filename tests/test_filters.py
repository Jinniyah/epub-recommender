import json

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import filters, profiles, wishes
from epub_recommender.config import Preferences


@pytest.fixture
def add(con, profile):
    """Add an owned book with a profile. `scores` and other profile fields can be changed."""
    def add(title, *, medium="ebook", status="present", scores=None, work=None, **changes):
        number = add_work(con, title, **(work or {}))
        add_copy(con, work_id=number, path=f"{title}.x", medium=medium, status=status)
        levels = {scale: {"why": "Made up.", "value": (scores or {}).get(scale, 0)} for scale in profiles.SCALES}
        add_row(con, "profile", work_id=number, model="pretend", prompt_version=profiles.VERSION,
                data=json.dumps(profile | {"scores": levels} | changes))
        return number
    return add


@pytest.fixture
def choose(con, silent):
    def choose(preferences=None, **wanted):
        """The titles that may be shown, and why the others may not."""
        choice = filters.choose(con, silent | wanted, preferences or Preferences())
        titles = dict(con.execute("SELECT id, title FROM work").fetchall())
        return [titles[work] for work in choice.profiles], dict(choice.left_out)
    return choose


def read(con, work, kind="finished"):
    add_row(con, "reading_event", work_id=work, kind=kind, source="manual")


def test_only_owned_books_are_shown(con, add, choose):
    add("Harbor")
    add("Lantern", status="missing")
    add("Zarrow", status="withdrawn")
    add_work(con, "Borrowed Elsewhere")
    assert choose() == (["Harbor"], {})


MEMOIR = {"work_type": "nonfiction", "genre_primary": "humor / satire",
          "nonfiction": {"subject": "food", "kind": "narrative", "depth": "introduction"}}


def test_nonfiction_is_only_shown_when_asked_for(add, choose):
    add("Harbor")
    add("Lantern", **MEMOIR)
    add("Zarrow", genre_primary="nonfiction")
    assert choose() == (["Harbor"], {"nonfiction": 2})
    assert choose(genres=["nonfiction"])[0] == choose(subjects=["food"])[0] == ["Harbor", "Lantern", "Zarrow"]
    assert choose(subjects=["food"], not_genres=["nonfiction"])[0] == ["Harbor"]


def test_essays_are_nonfiction_among_the_short_stories(add, choose):
    add("Harbor", work_type="collection")
    add("Lantern", **MEMOIR | {"work_type": "collection"})
    assert choose(short_stories=True)[0] == ["Harbor"]


def test_the_format_must_be_one_that_is_owned(con, add, choose):
    both = add("Harbor")
    add_copy(con, work_id=both, path="Harbor", medium="audiobook")
    add_copy(con, work_id=add("Lantern"), path="Lantern", medium="audiobook", status="missing")
    add("Quillet", medium="physical")
    assert choose(format="audio") == (["Harbor"], {"another format": 2})
    assert choose(format="digital")[0] == ["Harbor", "Lantern"]
    assert choose()[0] == ["Harbor", "Lantern", "Quillet"]


@pytest.mark.parametrize("kind, reason", [("started", "already read or started"), ("finished", "already read or started"),
                                          ("didnt_finish", "life is too short")])
def test_a_book_that_was_started_or_read_is_never_shown(con, add, choose, kind, reason):
    read(con, add("Harbor"), kind)
    for mode in ("new", "continue", wishes.NOT_SAID):
        assert choose(mode=mode) == ([], {reason: 1})


def test_new_and_continue_go_by_the_series(con, add, choose):
    one, other = (add_row(con, "series", name=name) for name in ("Lantern", "Zarrow"))
    read(con, add("Harbor", work={"series_id": one}))
    add("Quiet Lake", work={"series_id": one})
    add("Quillet", work={"series_id": other})
    read(con, add("Plumwick"))
    add("Ottermere")  # in no series, like the one before
    assert choose(mode="continue")[0] == ["Quiet Lake"]
    assert choose(mode="new")[0] == ["Quillet", "Ottermere"]
    assert choose()[0] == ["Quiet Lake", "Quillet", "Ottermere"]


def test_what_the_reader_said_in_a_search_only_counts_there(con, add, choose):
    """What keeps a book out of every search is its reading history."""
    add("Harbor", dont_recommend=True)
    work = add("Lantern")
    search = add_row(con, "search", request="made up", interpretation="{}")
    add_row(con, "feedback", search_id=search, work_id=work, outcome="never")
    add_row(con, "feedback", search_id=search, work_id=add("Quillet"), outcome="not_today")
    assert choose() == (["Lantern", "Quillet"], {"never recommend": 1})
    read(con, work, "didnt_finish")
    assert choose() == (["Quillet"], {"never recommend": 1, "life is too short": 1})


def test_short_stories_are_shown_only_when_asked_for(add, choose):
    add("Harbor")
    add("Lantern", work_type="collection")
    add("Quillet", work_type="anthology")
    add("Zarrow", work_type="omnibus")
    assert choose() == (["Harbor", "Zarrow"], {"short stories": 2})
    assert choose(short_stories=True) == (["Lantern", "Quillet"], {"not short stories": 2})


def test_the_catalogs_work_type_goes_before_the_ais(add, choose):
    add("Harbor", work_type="collection", work={"work_type": "novel"})
    assert choose()[0] == ["Harbor"]


def test_the_audience_comes_from_the_request_else_from_the_preferences(add, choose):
    for title, audience in (("Harbor", "children"), ("Lantern", "young adult"), ("Quillet", "adult")):
        add(title, audience=audience)
    assert choose() == (["Lantern", "Quillet"], {"another audience": 1})
    assert choose(audiences=["children"])[0] == ["Harbor"]
    assert choose(Preferences(audiences=("adult",)))[0] == ["Quillet"]


def test_the_highest_rating_comes_from_the_request_else_from_the_preferences(add, choose):
    add("Harbor")
    add("Lantern", scores={"violence": 2})
    add("Quillet", scores={"violence": 3})
    assert choose()[0] == ["Harbor", "Lantern", "Quillet"]
    assert choose(highest_rating="PG-13") == (["Harbor", "Lantern"], {"rated too high": 1})
    careful = Preferences(highest_rating="PG")
    assert choose(careful)[0] == ["Harbor"]
    assert choose(careful, highest_rating="NC-17")[0] == ["Harbor", "Lantern", "Quillet"]


def test_a_rating_limit_leaves_out_books_the_ai_wasnt_sure_of(add, choose):
    add("Harbor", confidence=0.2)
    assert choose()[0] == ["Harbor"]
    assert choose(highest_rating="PG-13") == ([], {"rating not sure": 1})


def test_a_book_without_a_profile_waits(con, choose):
    add_copy(con, work_id=add_work(con, "Harbor"), path="1.epub")
    assert choose() == ([], {"no profile yet": 1})


def test_what_only_changes_the_order_never_hides_a_book(add, choose):
    """ADR-007: turn-offs and genres are soft. The romance pairing isn't used at all."""
    add("Harbor", genre_primary="horror", content_warnings=["war"], length="doorstopper", scores={"romance": 2},
        romance_pairing=[{"pairing": "other", "role": "main"}])
    assert choose(genres=["cozy fantasy"], not_genres=["horror"], avoid=["war"], lengths=["short"],
                  scales=[{"scale": "romance", "lowest": 0, "highest": 0, "importance": "main wish"}])[0] == ["Harbor"]


def test_format_and_version_are_about_the_same_copy(con, add, choose):
    """A cleaned ebook and an ordinary audiobook don't make a cleaned audiobook."""
    work = add("Harbor")
    con.execute("DELETE FROM copy")
    add_copy(con, work_id=work, path="1.epub", version_kind="cleaned")
    add_copy(con, work_id=work, path="2", medium="audiobook")
    assert choose(version="cleaned")[0] == choose(format="digital", version="cleaned")[0] == ["Harbor"]
    assert choose(format="audio", version="cleaned") == ([], {"no cleaned copy": 1})
    assert choose(format="paper") == ([], {"another format": 1})
