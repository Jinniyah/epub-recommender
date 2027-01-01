import json

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import catalog, db, lookup, names, profiles, series
from epub_recommender.cli import main
from epub_recommender.common.csv_files import read_csv


@pytest.fixture
def shelf(con):
    """Books by Doe, who also writes as Roe: three in a series, one of them at an unknown place, and one alone."""
    for number, (title, author, where, place) in enumerate([
            ("Harbor", "Doe, Ann", "Lantern", 2), ("Quiet Lake", "Doe, Ann", "Lantern", 1),
            ("Plumwick", "Doe, Ann", "Lantern", None), ("Harbor Fennimore", "Roe, Bo", None, None)]):
        add_copy(con, path=f"{number}.epub", title=title, title_source="filename", author=author, author_source="filename",
                 series=where, series_number=place, format="epub")
    catalog.update_works(con)
    names.merge_people(con, names.find_person(con, "Roe, Bo"), names.find_person(con, "Doe, Ann"))
    series.place_works(con)
    con.commit()
    return con


def found(con, kind, text):
    return [hit.name for hit in lookup.KINDS[kind].find(con, text)]


def shown(con, kind, text):
    kind = lookup.KINDS[kind]
    [hit] = kind.find(con, text)
    return "\n".join(kind.lines(kind.gather(con, hit.id)))


def give_profile(con, work, data, version=profiles.VERSION):
    with con:
        add_row(con, "profile", work_id=work, data=json.dumps(data), model="pretend", prompt_version=version, confidence=0.9)


def test_the_exact_title_comes_before_titles_that_contain_it(shelf):
    assert found(shelf, "book", "the HARBOR") == ["Harbor, by Doe, Ann", "Harbor Fennimore, by Doe, Ann"]
    assert found(shelf, "book", "fennimore harbor") == ["Harbor Fennimore, by Doe, Ann"]
    assert found(shelf, "book", "Harb") == found(shelf, "book", " ") == []


@pytest.mark.parametrize("typed", ["Tarnwickle", "tarnwickles", "Tarnwickle's", "Tarnwickle’s", "tarnwickle second kettle",
                                   "the tarnwickle's second kettle", "ottermere kettle"])
def test_a_name_is_found_with_and_without_its_possessive(shelf, typed):
    add_copy(shelf, work_id=lookup.find_books(shelf, "Quiet Lake")[0].id, path="9.epub",
             title="The Tarnwickle's Second Kettle of Ottermere’s")
    assert found(shelf, "book", typed) == ["Quiet Lake, by Doe, Ann"]


def test_possessives_of_authors_and_series_and_a_plain_plural(shelf):
    names.add_series_alias(shelf, names.find_series(shelf, "Lantern")[0], "The Tarnwickle's Lamps")
    names.add_person_alias(shelf, names.find_person(shelf, "Doe, Ann"), "The Tarnwickle's Friend")
    assert found(shelf, "series", "tarnwickle")[0].startswith("Lantern") and found(shelf, "author", "tarnwickle friend") == ["Doe, Ann"]
    assert found(shelf, "series", "lamp") == []  # only a possessive, no other ending


def test_exactly_what_was_typed_comes_before_a_possessive(shelf):
    add_copy(shelf, work_id=lookup.find_books(shelf, "Plumwick")[0].id, path="8.epub", title="Kettle")
    add_copy(shelf, work_id=lookup.find_books(shelf, "Harbor")[0].id, path="9.epub", title="Kettle's")
    assert found(shelf, "book", "kettle") == ["Plumwick, by Doe, Ann", "Harbor, by Doe, Ann"]


def test_a_book_is_found_by_the_title_of_any_copy(shelf):
    work = lookup.find_books(shelf, "Quiet Lake")[0].id
    add_copy(shelf, work_id=work, path="9.epub", title="Quillet")
    assert found(shelf, "book", "quillet") == ["Quiet Lake, by Doe, Ann"]


def test_an_author_is_found_by_a_pen_name_and_shows_every_book(shelf):
    assert shown(shelf, "author", "Bo Roe").split("\n") == [
        "Doe, Ann", "Also: Roe, Bo", "", "Lantern", "  #1 Quiet Lake: not read", "  #2 Harbor: not read",
        "  #ZZ Plumwick: not read", "", "Not in a series", "  Harbor Fennimore: not read"]


@pytest.mark.parametrize("books, line", [
    ([(1, None), (2, None), (3, None), (5, None)], "You own #1 to #3 and #5 of this series."),
    ([(2, None), (1, None)], "You own #1 and #2 of this series."),
    ([(1, None), (1.5, None), (2, None), (3, None), (7, None)], "You own #1 to #3, #1.5 and #7 of this series."),
    ([(4, None)], "This is the only book you own in this series."),
    ([(None, None)], "This is the only book you own in this series."),
    ([(1, 3)], "You own #1 to #3 of this series."),  # one omnibus
    ([(1, 3), (2, None), (4, None)], "You own #1 to #4 of this series."),
    ([(1, None), (2, None), (None, None)], "You own #1 and #2 of this series, plus 1 with unknown position."),
    ([(None, None), (None, None)], "You own 2 books of this series, with unknown position."),
    ([], "You don't own any book of this series."),
])
def test_the_owned_books_of_a_series_are_told_in_one_line(con, books, line):
    lantern = add_row(con, "series", name="Lantern")
    for number, (first, last) in enumerate(books):
        work = add_work(con, f"Quillet {number}", series_id=lantern, series_number=first)
        add_copy(con, work_id=work, path=f"{number}.epub", series="Lantern", series_number=first, series_last_number=last)
    gone = add_work(con, "Zarrow", series_id=lantern, series_number=6)
    for status in ("missing", "withdrawn"):
        add_copy(con, work_id=gone, path=f"{status}.epub", status=status)
    add_work(con, "Plumwick", series_id=lantern, series_number=8)  # known, but never owned
    assert lookup.owned_of_series(con, lantern) == line


def test_a_book_and_its_series_both_say_what_is_owned(shelf):
    line = "You own #1 and #2 of this series, plus 1 with unknown position."
    assert line in shown(shelf, "book", "Quiet Lake") and line in shown(shelf, "series", "Lantern")
    assert "You own" not in shown(shelf, "book", "Harbor Fennimore")


def test_a_series_is_shown_in_order_with_where_to_start(shelf):
    [number] = names.find_series(shelf, "Lantern")
    universe = names.add_series(shelf, "Zarrow")
    shelf.execute("UPDATE series SET parent_id = ? WHERE id = ?", (universe, number))
    names.add_series_alias(shelf, number, "The Old Lamps")
    text = shown(shelf, "series", "old lamps")
    assert text.startswith("Lantern\nAlso: The Old Lamps\nPart of: Zarrow\nStart with: Quiet Lake\nPlace unknown (#ZZ): 1\n")
    assert text.index("#1 Quiet Lake") < text.index("#2 Harbor") < text.index("#ZZ Plumwick")
    assert "Contains: Lantern\nStart with: not known yet" in shown(shelf, "series", "Zarrow")


def test_a_collection_is_never_the_start_but_the_readers_choice_is(shelf):
    shelf.execute("UPDATE work SET work_type = 'collection' WHERE title = 'Quiet Lake'")
    assert "Start with: Harbor" in shown(shelf, "series", "Lantern")
    shelf.execute("UPDATE series SET entry_work_id = (SELECT id FROM work WHERE title = 'Plumwick')")
    assert "Start with: Plumwick" in shown(shelf, "series", "Lantern")


def test_a_book_shows_its_copies_history_and_profile(shelf, profile):
    work = lookup.find_books(shelf, "Quiet Lake")[0].id
    add_copy(shelf, work_id=work, libib_id="77", medium="physical", format="paperback", status="missing")
    add_row(shelf, "reading_event", work_id=work, kind="didnt_finish", date="2001-02", rating=2.5, reason="Too damp",
            source="manual")
    omnibus = add_copy(shelf, path="all.epub", title="Lantern 1-3")
    add_row(shelf, "omnibus_work", copy_id=omnibus, work_id=work)
    profile["scores"]["romance"]["value"] = 2
    give_profile(shelf, work, profile | {"romance_pairing": [{"pairing": "M/F", "role": "main"}],
                                         "content_warnings": ["war"], "changes_over_time": "Darker."})
    text = shown(shelf, "book", "Quiet Lake")
    for part in ("Series: Lantern #1", "Reading: life is too short, 2.5 of 5 stars", "life is too short 2001-02, from manual: Too damp",
                 "ebook, epub, original, Kindle, present\n    0.epub".replace("0.", "1."), "physical, paperback, original, Kindle, missing",
                 "Libib 77", "also in: all.epub (present)", "by pretend", "Rating: PG-13 (war)", "Genre: cozy fantasy",
                 "romance: major thread (2 of 3), M/F", "Later: Darker."):
        assert part in text


def test_a_book_without_a_present_copy_is_marked(shelf):
    shelf.execute("UPDATE copy SET status = 'missing' WHERE title = 'Harbor'")
    assert "#2 Harbor: not read, not owned" in shown(shelf, "series", "Lantern")


def test_only_the_newest_profile_from_the_current_question_counts(shelf, profile):
    work = lookup.find_books(shelf, "Plumwick")[0].id
    give_profile(shelf, work, {"old": True}, version="older")
    assert "Profile: none yet" in shown(shelf, "book", "Plumwick")
    give_profile(shelf, work, profile)
    give_profile(shelf, work, profile | {"hook": "The newest."})
    assert "The newest." in shown(shelf, "book", "Plumwick")


@pytest.fixture
def command(shelf, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")

    def run(*words):
        code = main(["lookup", *words])
        out = capsys.readouterr()
        return code, out.out, out.err
    return run


def test_several_hits_are_listed_to_pick_from(command):
    code, out, _ = command("book", "harbor")
    assert code == 0 and "2 found." in out and "  2. Harbor Fennimore, by Doe, Ann" in out
    assert command("book", "harbor", "--pick", "2")[1].startswith("Harbor Fennimore\n")
    assert "only 2 to pick from" in command("book", "harbor", "--pick", "3")[2]


def test_nothing_found_says_so(command):
    code, _, error = command("author", "Fennimore")
    assert code == 1 and "No author found" in error


def test_long_lists_are_cut(command, shelf):
    with shelf:
        for number in range(30):
            add_work(shelf, f"Ottermere {number}")
    assert "and 10 more" in command("book", "ottermere")[1]


def test_json_is_for_scripts(command):
    assert json.loads(command("book", "Quiet", "Lake", "--json")[1])["series"] == "Lantern"
    assert [hit["name"] for hit in json.loads(command("book", "harbor", "--json")[1])] == [
        "Harbor, by Doe, Ann", "Harbor Fennimore, by Doe, Ann"]


def test_looking_things_up_makes_no_backup(command, tmp_path):
    """It only reads, and only so many backups are kept: these would push out the useful ones."""
    command("book", "harbor")
    assert not (tmp_path / "backups").exists()


def test_control_characters_never_reach_the_terminal(command, shelf):
    with shelf:
        add_work(shelf, "Zarrow \x1b[2J", title_key="zarrow")
    assert "\x1b" not in command("book", "zarrow")[1]


def test_the_old_name_of_the_number_search_sends_nothing():
    with pytest.raises(SystemExit):
        main(["lookup", "--send"])


@pytest.fixture
def paired(shelf, profile):
    """Give a book a profile with these pairings. The first is the main one."""
    def give(title, *pairings, level=2, confidence=0.9):
        [hit] = [hit for hit in lookup.find_books(shelf, title) if hit.name.startswith(f"{title},")]
        roles = ["main"] + ["side plot"] * len(pairings)
        scores = profile["scores"] | {"romance": {"why": "Made up.", "value": level}}
        give_profile(shelf, hit.id, profile | {"scores": scores, "confidence": confidence, "romance_pairing": [
            {"pairing": pairing, "role": role} for pairing, role in zip(pairings, roles, strict=False)]})
        return hit.id
    return give


def titles(con, pairing):
    return [item["title"] for item in lookup.with_pairing(con, pairing)]


def test_owned_books_are_listed_by_romance_pairing(shelf, paired):
    paired("Harbor", "M/F")
    paired("Quiet Lake", "F/F", "M/F")
    paired("Plumwick", level=0)
    assert titles(shelf, "M/F") == ["Harbor", "Quiet Lake"]  # side plots too
    assert titles(shelf, "F/F") == ["Quiet Lake"]
    assert titles(shelf, "none") == ["Plumwick"]
    shelf.execute("UPDATE copy SET status = 'missing' WHERE title = 'Harbor'")
    assert titles(shelf, "M/F") == ["Quiet Lake"]


def test_a_pairing_the_ai_wasnt_sure_of_is_listed_as_unknown(shelf, paired):
    paired("Harbor", "M/F", confidence=0.2)
    paired("Quiet Lake", "unknown")
    assert titles(shelf, "M/F") == [] and titles(shelf, "unknown") == ["Harbor", "Quiet Lake"]


def test_the_pairing_list_names_every_copy_and_can_be_a_csv(command, shelf, paired, tmp_path):
    with shelf:
        add_copy(shelf, work_id=paired("Harbor", "M/F"), libib_id="77", medium="physical", format="paperback")
    code, out, _ = command("romance-pairing", "m/f", "--csv")
    assert code == 0
    assert out.startswith("Harbor, by Doe, Ann: M/F\n    0.epub\n    physical, Libib 77\n1 books with romance pairing: M/F.\n")
    assert "3 books have no profile yet" in out
    rows = read_csv(tmp_path / "romance_pairing.csv")
    assert [(row["Title"], row["Format"], row["Path"]) for row in rows] == [
        ("Harbor", "epub", "0.epub"), ("Harbor", "paperback", "physical, Libib 77")]
    assert json.loads(command("romance-pairing", "M/F", "--json")[1])[0]["title"] == "Harbor"


def test_an_unknown_kind_of_pairing_is_refused(command):
    with pytest.raises(SystemExit):
        command("romance-pairing", "plumwickian")
