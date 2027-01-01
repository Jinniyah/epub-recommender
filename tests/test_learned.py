"""What was said and rated before changes later searches. Every book here is made up, and no AI is asked."""
import json
from datetime import date, timedelta
from itertools import count
from pathlib import Path

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import answers, config, db, history, learned, profiles, ranking, wishes
from epub_recommender.cli import main
from epub_recommender.common.llm import Answer, Usage
from epub_recommender.common.normalize import author_key
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences
from epub_recommender.lookup import current_profiles
from epub_recommender.search import results

TODAY = date(2998, 2, 3)
SAID, RATED = ranking.SAID, ranking.RATED


def days_ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


@pytest.fixture
def add(con, profile):
    """Add an owned book. `scores` are the levels that differ from the usual ones."""
    def add(title, author="Doe, Ann", *, scores=None, **changes):
        work = add_work(con, title)
        add_copy(con, work_id=work, path=f"{work}.epub")
        levels = {scale: {"why": "Made up.", "value": (scores or {}).get(scale, 0)} for scale in profiles.SCALES}
        add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION,
                data=json.dumps(profile | {"scores": levels} | changes))
        person = con.execute("SELECT id FROM person WHERE name = ?", (author,)).fetchone()
        add_row(con, "work_author", work_id=work, person_id=person[0] if person else add_row(con, "person", name=author), position=1)
        return work
    return add


@pytest.fixture
def start(con, silent):
    """Begin a search with these wishes. Each is another request, because the answer to the same one is remembered."""
    numbers = count(1)
    return lambda **wanted: wishes.start(con, f"tale {next(numbers)}", lambda _: Answer(silent | wanted, Usage()), Llm()).id


@pytest.fixture
def say(con, start):
    """Say in a search of its own why a book doesn't fit."""
    def say(work, *codes, days=0, search=None, **more):
        given = answers.give(con, search or start(), work, Llm(), codes, **more)
        con.execute("UPDATE feedback SET created_at = ? WHERE id = ?", (f"{days_ago(days)}T12:00:00Z", given.id))
        return given.id
    return say


@pytest.fixture
def rate(con):
    def rate(work, stars, days=0, **values):
        event = {"kind": "finished", "date": days_ago(days), "source": "manual", "created_at": f"{days_ago(days)}T12:00:00Z"}
        return add_row(con, "reading_event", work_id=work, rating=stars, **event | values)
    return rate


@pytest.fixture
def known(con):
    """What was learned, by trait: how much it counts, and below 0 if it's against."""
    def known(search=0):
        return {item.traits[0]: item.strength * (1 if item.wants == "more" and not item.only_lowers else -1)
                for item in learned.adjustments(con, search, TODAY, current_profiles(con))}
    return known


@pytest.fixture
def find(con, start):
    def find(search=None, preferences=None, **wanted):
        settings = Config(Library("x"), (), Libib(), preferences or Preferences(), Llm(), App())
        return {pick.work_id: pick for pick in results(con, search or start(**wanted), settings, today=TODAY).picks}
    return find


# ---- What counts

def test_a_reason_counts_from_the_first_book_and_more_as_others_agree_up_to_a_limit(add, say, known):
    for books, strength in ((1, SAID), (2, 2 * SAID), (3, ranking.MOST_SAID), (4, ranking.MOST_SAID)):
        say(add(f"Harbor {books}", scores={"violence": 2}), "less:violence")
        assert known() == {"violence": -strength}


def test_an_undone_answer_an_unticked_box_and_a_removed_reason_dont_count(con, add, say, known):
    books = [add(title, scores={"violence": 2}) for title in ("Harbor", "Quillet", "Zarrow")]
    undone = say(books[0], "less:violence")
    say(books[1], "less:violence", carry_forward=False)
    removed = say(books[2], "less:violence")
    con.execute("UPDATE feedback_reason SET removed_at = '2998-02-03T00:00:00Z' WHERE feedback_id = ?", (removed,))
    assert known() == {"violence": -SAID}
    answers.undo(con, undone)
    assert known() == {}


def test_life_is_too_short_without_a_reason_teaches_nothing(add, say, known):
    for title in ("Harbor", "Quillet", "Zarrow"):
        say(add(title, tone=["bleak"]), outcome="never")
    assert known() == {}


def test_the_same_reason_about_the_same_book_counts_once_by_the_newest_answer(add, say, known):
    book = add("Harbor", scores={"violence": 2})
    say(book, "less:violence", days=2 * ranking.HALF_AFTER)
    say(book, "less:violence", days=ranking.HALF_AFTER)
    assert known() == {"violence": pytest.approx(-SAID / 2)}


@pytest.fixture
def library(add):
    """Enough ordinary books that what's rare among them can teach something."""
    return [add(f"Plumwick {number}", "Roe, Bo") for number in range(10)]


@pytest.mark.parametrize(("stars", "direction"), [(5, 1), (4, 1), (3.5, 0), (3, 0), (2.5, 0), (2, -1), (0.5, -1)])
def test_ratings_count_for_or_against_a_trait_once_two_books_agree(library, add, rate, known, stars, direction):
    rate(add("Harbor", "Roe, Ben", tone=["eerie"]), stars)
    assert known() == {}
    rate(add("Quillet", "Poe, Cy", tone=["eerie"]), stars)
    assert known().get("tone:eerie", 0) == direction * 2 * RATED


def test_what_ratings_teach_has_a_limit(library, add, rate, known):
    for number in range(6):
        rate(add(f"Harbor {number}", f"Poe, Cy {number}", tone=["eerie"]), 5)
    assert known() == {"tone:eerie": ranking.MOST_RATED}


def test_books_marked_as_read_without_a_rating_teach_nothing(con, library, known):
    history.mark_read(con, library[:5], "", date.today())
    assert known() == {}


def test_what_most_books_have_teaches_nothing(add, rate, known):
    for number in range(4):
        add(f"Plumwick {number}", "Roe, Bo", tone=["eerie"] if number < 2 else ["epic"])
    for title in ("Harbor", "Quillet"):
        rate(add(title, tone=["eerie"]), 5)
    assert set(known()) == {"author:Doe, Ann"}  # 4 of 6 are eerie


def test_a_liked_book_never_teaches_to_want_its_content_warnings(library, add, rate, known):
    books = [add(title, content_warnings=["war"]) for title in ("Harbor", "Quillet")]
    for book in books:
        rate(book, 5)
    assert "content_warnings:war" not in known()
    for book in books:
        rate(book, 1)  # the newest rating of a book is the one that counts
    assert known()["content_warnings:war"] == -2 * RATED


# ---- For, against and fading

def test_opposite_reasons_cancel_out(add, say, known):
    say(add("Harbor", scores={"violence": 2}), "less:violence")
    say(add("Quillet", scores={"violence": 1}), "more:violence")
    assert known() == {}


def test_opposite_ratings_are_set_off_against_each_other(library, add, rate, known):
    for number, stars in enumerate((5, 5, 5, 1)):
        rate(add(f"Harbor {number}", tone=["eerie"]), stars)
    assert known()["tone:eerie"] == 2 * RATED


@pytest.mark.parametrize("days, share", [(0, 1), (180, 1 / 2), (360, 1 / 4)])
def test_everything_counts_half_after_every_half_year(library, add, say, rate, known, days, share):
    say(add("Zarrow", "Roe, Ben", scores={"violence": 2}), "less:violence", days=days)
    for title in ("Harbor", "Quillet"):
        rate(add(title, tone=["eerie"]), 5, days)
    assert (known()["violence"], known()["tone:eerie"]) == (pytest.approx(-SAID * share), pytest.approx(2 * RATED * share))


def test_a_rating_without_a_date_counts_from_the_day_it_was_saved(library, add, rate, known):
    for title in ("Harbor", "Quillet"):
        rate(add(title, tone=["eerie"]), 5, 180, date=None)
    assert known()["tone:eerie"] == pytest.approx(RATED)


def test_what_has_faded_away_is_gone(add, say, known):
    say(add("Harbor", scores={"violence": 2}), "less:violence", days=5 * 365)
    assert known() == {}


# ---- In a search

def test_a_reason_from_an_earlier_search_lowers_books_at_that_level_or_more(add, say, find):
    say(add("Harbor", scores={"violence": 2}), "less:violence")
    graphic, mild = add("Quillet", scores={"violence": 3}), add("Zarrow", scores={"violence": 1})
    found = find()
    assert found[graphic].but == ["you've said before: too violent"] and found[mild].but == []
    assert list(found).index(mild) < list(found).index(graphic)


def test_too_little_lowers_and_never_lifts(add, say, find):
    say(add("Harbor", scores={"humor_level": 1}), "more:humor_level")
    solemn, droll = add("Quillet"), add("Zarrow", scores={"humor_level": 2})
    found = find()
    assert found[droll].score == 0 and found[solemn].but == ["you've said before: not funny enough"]


def test_too_long_counts_from_the_shortest_book_it_was_said_about(add, say, find, known):
    say(add("Harbor", length="doorstopper"), "less:length:doorstopper")
    say(add("Quillet", length="long"), "less:length:long")
    longer = add("Zarrow", length="doorstopper")
    assert find()[longer].score == -2 * SAID and len(known()) == 1


def test_a_changed_author_name_still_counts(con, add, say, find):
    say(add("Harbor"), "less:author:Doe, Ann")
    other = add("Quillet")
    con.execute("INSERT OR IGNORE INTO person_alias (key, person_id, name) SELECT ?, id, name FROM person", (author_key("Doe, Ann"),))
    con.execute("UPDATE person SET name = 'Doe, Anna'")
    assert find()[other].but == ["you've said before: not this author: Anna Doe"]


@pytest.mark.parametrize(("code", "book", "asked"), [
    ("less:violence", {"scores": {"violence": 2}},
     {"scales": [{"scale": "violence", "lowest": 2, "highest": 3, "importance": "main wish"}]}),
    ("less:genre:horror", {"genre_primary": "horror"}, {"genres": ["horror"]}),
    ("less:length:long", {"length": "long"}, {"lengths": ["long"]}),
    ("less:audience:young adult", {"audience": "young adult"}, {"audiences": ["young adult"]})])
def test_the_request_wins_over_what_was_said_before(add, say, find, code, book, asked):
    say(add("Harbor", **book), code)
    other = add("Quillet", **book)
    assert find()[other].but and find(**asked)[other].but == []


def test_a_reason_of_this_search_counts_once(add, say, find, start):
    search, rejected = start(), add("Harbor", scores={"violence": 2})
    other = add("Quillet", scores={"violence": 2})
    say(rejected, "less:violence")
    say(rejected, "less:violence", search=search)
    found = find(search)
    assert found[other].score == -answers.STRENGTH and found[other].but == ["too violent"]


def test_many_ratings_never_drown_out_a_reason(library, add, say, rate, find):
    traits = {"scores": {"humor_level": 3, "romance": 3}, "tone": ["eerie", "epic"], "style": ["witty"], "genre_primary": "mystery"}
    for number in range(10):
        rate(add(f"Harbor {number}", **traits), 5)
    for number in range(15):
        add(f"Fennimore {number}", "Roe, Bo")
    alike = add("Quillet", **traits)
    before = find()[alike]
    assert 0 < before.score <= ranking.RATINGS
    say(add("Zarrow", "Poe, Cy", genre_primary="mystery", scores={"violence": 2}), "less:genre:mystery")
    assert find()[alike].score <= before.score - SAID * 0.5


def test_ratings_keep_their_differences_when_they_are_made_smaller(library, add, rate, known):
    for number in range(4):
        rate(add(f"Harbor {number}", tone=["eerie"], style=["witty", "lyrical"] if number < 2 else ["witty"]), 5)
    found = known()
    assert found["style:witty"] == found["tone:eerie"] == 2 * found["style:lyrical"]
    assert sum(found.values()) == pytest.approx(ranking.RATINGS)


def test_reasons_of_one_kind_are_told_in_one_sentence(library, add, say, rate, find):
    for title in ("Harbor", "Quillet"):
        rate(add(title, tone=["eerie"], scores={"romance": 2}), 5)
    say(add("Zarrow", "Poe, Cy", scores={"violence": 2}, length="long"), "less:violence", "less:length:long")
    alike = add("Lantern", "Roe, Bo", tone=["eerie"], scores={"romance": 2, "violence": 2}, length="long")
    pick = find()[alike]
    assert pick.why == ["you liked other books with romance and an eerie tone"]
    assert pick.but == ["you've said before: too violent and too long"]


def test_likes_and_all_that_was_learned_share_one_limit(library, add, say, find):
    for number in range(4):
        say(add(f"Harbor {number}", "Roe, Ben", scores={"violence": 2, "politics": 2}), "less:violence", "less:politics")
    worst = add("Zarrow", scores={"violence": 3, "politics": 3, "romance": 3})
    assert find(preferences=Preferences(turn_offs=("romance",)))[worst].score == -ranking.MOST_STANDING


def test_books_with_something_the_reader_minded_before_are_disliked_for_the_ai_order(con, library, add, say, rate, silent):
    say(add("Harbor", "Roe, Ben", scores={"humor_level": 1}), "more:humor_level")
    for title in ("Quillet", "Zarrow"):
        rate(add(title, "Poe, Cy", tone=["eerie"]), 1)
    solemn, droll = add("Lantern"), add("Ottermere", scores={"humor_level": 2})
    eerie = add("Fennimore", tone=["eerie"], scores={"humor_level": 2})
    books = {work: profile for work, profile in answers.with_authors(con, current_profiles(con)).items() if work in (solemn, droll, eerie)}
    assert ranking.disliked(books, silent, learned.adjustments(con, 0, TODAY, current_profiles(con))) == {solemn, eerie}


def test_undo_brings_back_the_picks_of_later_searches(con, library, add, say, rate, find):
    book = add("Harbor", tone=["eerie"], scores={"violence": 2})
    add("Quillet", tone=["eerie"], scores={"violence": 2})
    before = find()
    answer = say(book, "less:violence")
    assert find() != before
    answers.undo(con, answer)
    assert find() == before


# ---- Seeing and correcting it (SET-5)

def removed(con):
    return [number for (number,) in con.execute("SELECT id FROM feedback_reason WHERE removed_at IS NOT NULL ORDER BY id")]


def test_a_forgotten_reason_takes_the_older_answers_about_that_book_with_it(con, add, say, known):
    book, other = add("Harbor", scores={"violence": 2}), add("Quillet", scores={"violence": 2})
    say(book, "less:violence", days=30), say(book, "less:violence")
    say(other, "less:violence"), say(book, "less:violence", carry_forward=False)
    [line] = learned.from_reasons(con, TODAY)
    assert {source.work for source in line.books} == {book, other}
    gone = learned.forget(con, [next(source.reason for source in line.books if source.work == book)])
    assert removed(con) == sorted(gone) == [1, 2] and known() == {"violence": -SAID}
    learned.remember(con, gone)
    assert not removed(con) and known() == {"violence": -2 * SAID}


def test_forgetting_leaves_the_search_it_was_said_in_as_it_was(con, add, say, start, find):
    search, book = start(), add("Harbor", scores={"violence": 2})
    add("Quillet", scores={"violence": 2})
    say(book, "less:violence", search=search)
    before, later = find(search), find()
    [line] = learned.from_reasons(con, TODAY)
    learned.forget(con, [line.books[0].reason])
    assert find(search) == before and find() != later


def test_what_was_said_again_after_forgetting_counts(con, add, say, known):
    book = add("Harbor", scores={"violence": 2})
    say(book, "less:violence")
    learned.forget(con, [1])
    say(book, "less:violence")
    assert known() == {"violence": -SAID}


def test_a_line_says_how_strong_it_is_and_how_many_disagree(con, add, say):
    words = []
    for number in range(3):
        say(add(f"Harbor {number}", scores={"violence": 2}), "less:violence")
        words += [line.strength for line in learned.from_reasons(con, TODAY)]
    assert words == ["mild", "medium", "strong"]
    say(add("Quillet", scores={"violence": 1}), "more:violence")
    [line] = learned.from_reasons(con, TODAY)
    assert (line.name, line.strength, line.against, len(line.books)) == ("too violent", "medium", 1, 3)


def test_the_command_shows_the_same_and_changes_nothing(con, library, add, say, rate, monkeypatch, capsys):
    say(add("Harbor", "Roe, Ben", scores={"violence": 2}), "less:violence")
    for title in ("Quillet", "Zarrow"):
        rate(add(title, "Poe, Cy", tone=["eerie"]), 5)
    con.commit()
    settings = Config(Library("x"), (), Libib(), Preferences(likes=("lyrical",)), Llm(), App())
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", Path(con.execute("PRAGMA database_list").fetchone()["file"]))
    before = list(con.iterdump())
    assert main(["learned"]) == 0
    shown = capsys.readouterr().out
    for text in ("too violent (mild)", "Harbor, 2998-02-03", "you liked books with an eerie tone", "Zarrow, 2998-02-03, 5 stars",
                 "Likes: lyrical"):
        assert text in shown
    assert list(con.iterdump()) == before
