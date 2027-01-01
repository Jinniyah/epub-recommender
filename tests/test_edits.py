"""Corrections of details and scores: they win over the files, survive a scan, and can be undone exactly."""
import json

import pytest
from builders import add_copy, add_row

from epub_recommender import catalog, corrections, edits, enrich, lookup, profiles, series
from epub_recommender.common.csv_files import read_csv, write_csv
from epub_recommender.errors import AppError


@pytest.fixture
def scan(con, tmp_path):
    """The part of a scan after the files were read."""
    def scan():
        series.apply_edits(con, tmp_path / series.FILE)
        catalog.update_works(con)
        series.place_works(con)
        series.update_list(con, tmp_path / series.FILE)
    return scan


@pytest.fixture
def add(con, scan):
    """Add a file and scan. Returns the ID of its book."""
    def add(title="Harbor", author="Doe, Ann", name="Lantern", number=None, **values):
        count = con.execute("SELECT count(*) FROM copy").fetchone()[0]
        copy = add_copy(con, **{"path": f"{count}.epub", "title": title, "title_source": "filename", "author": author,
                                "author_source": "filename",
                                "series": name, "series_number": number, "series_source": "filename" if name else None} | values)
        scan()
        return con.execute("SELECT work_id FROM copy WHERE id = ?", (copy,)).fetchone()[0]
    return add


@pytest.fixture
def describe(con, profile):
    """Give a book a profile, as the AI would."""
    def describe(work, **levels):
        data = profile | {"scores": {scale: {"why": "Made up.", "value": levels.get(scale, 0)} for scale in profiles.SCALES}}
        add_row(con, "profile", work_id=work, model="pretend", prompt_version=profiles.VERSION, data=json.dumps(data))
    return describe


@pytest.fixture
def form(con):
    """What the form of a book sends, with these fields typed over."""
    def form(work, **typed):
        details = edits.details(con, work)
        shown = {"title": details["title"].value, "authors": edits.in_words(details["authors"].value), "series": details["series"].value,
                 "number": "" if details["number"].value is None else f"{details['number'].value:g}",
                 "description": details["description"].value, "start": ""}
        return (dict.fromkeys(edits.SCORES, "0") | shown
                | {scale: str(details[scale].value) for scale in edits.SCORES if scale in details} | typed)
    return form


@pytest.fixture
def edit(con, form):
    return lambda work, same=None, **typed: edits.save(con, work, form(work, **typed), same)


@pytest.fixture
def book(con):
    """Title, authors, series and number, as every page has them."""
    def book(work):
        [facts] = lookup.books(con, [work])
        return facts["title"], facts["authors"], facts["series"], facts["series_number"]
    return book


@pytest.fixture
def everything(con):
    """The whole library, without the log and the order of the rows."""
    def everything():
        tables = ("work", "copy", "work_author", "reading_event", "correction", "different_book", "list_item",
                  "work_description", "number_suggestion")
        return {table: sorted(map(repr, map(tuple, con.execute(f"SELECT * FROM {table}")))) for table in tables}
    return everything


def test_an_edit_wins_over_the_files_and_stays_after_every_scan(add, edit, book, scan):
    work = add()
    edit(work, title="Quiet Lake", authors="Bo Roe and Cy Poe", series="Zarrow", number="2.5")
    for _ in range(2):
        assert book(work) == ("Quiet Lake", "Roe, Bo; Poe, Cy", "Zarrow", 2.5)
        scan()


def test_not_sure_is_an_answer_that_a_scan_doesnt_fill_in(con, add, edit, book, scan):
    work = add(number=3)
    edit(work, number="")
    scan()
    assert book(work)[3] is None
    assert con.execute("SELECT series_number_source FROM work").fetchone()[0] == "manual"


def test_a_book_can_be_taken_out_of_its_series(add, edit, book, scan):
    work = add(number=3)
    edit(work, series="")
    scan()
    assert book(work)[2:] == (None, None)


def test_a_new_series_name_keeps_the_number(add, edit, book):
    work = add(number=3)
    edit(work, series="Plumwick")
    assert book(work)[2:] == ("Plumwick", 3)


def test_undo_brings_back_exactly_how_it_was(con, add, edit, everything):
    work = add(number=3)
    before = everything()
    done = edit(work, title="Quiet Lake", authors="Bo Roe", series="Zarrow", number="1", description="A lamp.")
    assert everything() != before
    edits.take_back(con, done.change)
    assert everything() == before


def test_an_undo_is_refused_after_a_later_edit(con, add, edit):
    work = add()
    first = edit(work, title="Quiet Lake")
    edit(work, title="Quillet")
    with pytest.raises(AppError, match="changed again"):
        edits.take_back(con, first.change)


def test_typing_the_default_again_removes_the_correction(con, add, edit, book):
    work = add(number=3)
    edit(work, title="Quiet Lake", series="Zarrow")
    edit(work, title="Harbor", series="Lantern")
    assert corrections.of(con, work) == {} and book(work) == ("Harbor", "Doe, Ann", "Lantern", 3)


def test_the_default_follows_the_files(con, add, edit, scan):
    work = add()
    edit(work, title="Quiet Lake")
    con.execute("UPDATE copy SET title = 'Harbour'")
    scan()
    assert edits.details(con, work)["title"] == edits.Detail("Quiet Lake", "Harbour", "filename")


def test_the_copies_of_an_edited_book_stay_together_when_only_some_are_renamed(con, add, edit, scan):
    work = add(number=4)
    assert add(number=4, medium="audiobook") == work
    edit(work, title="Quiet Lake", number="5")
    con.execute("UPDATE copy SET title = 'Quiet Lake', series_number = 5 WHERE medium = 'audiobook'")
    scan()
    assert {row[0] for row in con.execute("SELECT work_id FROM copy")} == {work}


def test_a_new_file_with_the_corrected_name_belongs_to_the_book(add, edit):
    work = add()
    edit(work, title="Quiet Lake")
    assert add("Quiet Lake") == work


def test_books_that_differ_in_number_arent_joined_by_correcting_one(con, add, edit, scan):
    one, other = add(number=1), add(number=2)
    assert one != other
    edit(one, number="3")
    scan()
    assert len({row[0] for row in con.execute("SELECT work_id FROM copy")}) == 2


def test_the_same_title_and_author_ask_before_anything_is_saved(con, add, edit, everything):
    work, other = add(), add("Quiet Lake")
    before = everything()
    assert edit(work, title="The Quiet Lake") == edits.Saved(same_as=other) and everything() == before


def test_the_same_book_keeps_both_histories_and_undo_takes_them_apart(con, add, edit, everything, book, scan):
    work, other = add(), add("Quiet Lake", medium="audiobook")
    add_row(con, "work_description", work_id=other, source="Open Library", text="A lake.")
    add_row(con, "list_item", list="tbr", work_id=other, place=1)
    for number in (work, other):
        add_row(con, "reading_event", work_id=number, kind="finished", source="manual")
    before = everything()
    done = edit(work, same=True, title="Quiet Lake")
    scan()
    assert book(work)[0] == "Quiet Lake"
    for table, count in (("copy", 2), ("reading_event", 2), ("work_description", 1), ("list_item", 1)):
        assert con.execute(f"SELECT count(*) FROM {table} WHERE work_id = ?", (work,)).fetchone()[0] == count
    edits.take_back(con, done.change)
    assert everything() == before


def test_books_kept_apart_stay_apart_and_arent_asked_about_again(con, add, edit, scan):
    work, other = add(), add("Quiet Lake")
    done = edit(work, same=False, title="Quiet Lake")
    con.execute("UPDATE copy SET title = 'Quiet Lake'")  # also when the file has the new name
    scan()
    assert sorted(row[0] for row in con.execute("SELECT work_id FROM copy")) == [work, other]
    assert edit(work, title="The Quiet Lake").change
    assert done.change


def test_a_book_without_files_can_be_edited_too(con, add, edit, book, scan):
    work = add(name=None)
    con.execute("DELETE FROM copy")
    done = edit(work, title="Quiet Lake")
    scan()
    assert book(work)[0] == "Quiet Lake"
    edits.take_back(con, done.change)
    assert book(work)[0] == "Harbor"


@pytest.mark.parametrize("typed, message", [
    ({"title": "  "}, "needs a title"), ({"title": "a" * 301}, "too long"), ({"authors": ""}, "Type the author"),
    ({"number": "first"}, "like 3 or 2.5"), ({"number": "-1"}, "like 3 or 2.5"), ({"violence": "4"}, "from 0 to 3"),
    ({"start": "99"}, "from the list")])
def test_what_makes_no_sense_isnt_saved(con, add, edit, describe, typed, message):
    work = add()
    describe(work)
    with pytest.raises(AppError, match=message):
        edit(work, **typed)
    assert corrections.of(con, work) == {}


def test_nothing_different_is_no_change(add, edit):
    assert edit(add(number=1)) == edits.Saved()


def test_a_known_author_keeps_the_name_the_app_uses(add, edit, book):
    add("Quillet", "Van Doe, Ann")
    work = add()
    edit(work, authors="Ann Van Doe")
    assert book(work)[1] == "Van Doe, Ann"


def test_the_readers_scores_count_everywhere_and_outlast_a_new_profile(con, add, edit, describe):
    work = add()
    describe(work, violence=1)
    edit(work, violence="3", romance="2")
    describe(work, violence=0)
    profile = lookup.current_profiles(con)[work]
    assert profile["scores"]["violence"]["value"] == 3 and profiles.content_rating(profile).label == "R"
    assert profiles.pairing_label(profile) == "unknown"
    assert edits.details(con, work)["violence"] == edits.Detail(3, 0, "ai")


def test_a_typed_description_is_what_the_ai_gets_next_time(con, add, edit, describe):
    work = add(blurb="From the file.", blurb_source="file")
    describe(work)
    assert enrich.pending(con) == []
    con.execute("UPDATE profile SET created_at = '2001-02-03T00:00:00Z'")
    edit(work, description="A lamp by the lake.")
    [waiting] = enrich.pending(con)
    assert "A lamp by the lake." in waiting.details and lookup.described_before_change(con, work)


def test_an_older_series_list_doesnt_undo_a_start_or_a_title(con, tmp_path, add, edit, scan):
    first, second = add(number=1), add("Quillet", number=2)
    path = tmp_path / series.FILE
    rows = read_csv(path)
    write_csv(path, series.COLUMNS, [row | {series.START: "Quillet"} for row in rows])
    scan()
    edit(second, title="Quiet Lake")
    scan()
    edit(first, start=str(first))
    scan()
    assert con.execute("SELECT entry_work_id FROM series").fetchone()[0] == first


def test_changes_are_listed_and_undone_one_by_one(con, add, edit, book, scan):
    work = add(number=3)
    edit(work, title="Quiet Lake", number="")
    assert [(change["name"], change["was"], change["now"]) for change in edits.changes(con)] == [
        ("Number in the series", "3", "not sure"), ("Title", "Harbor", "Quiet Lake")]
    edits.undo_detail(con, work, "title")
    assert book(work)[0] == "Harbor" and len(edits.changes(con)) == 1
    with pytest.raises(AppError, match="already undone"):
        edits.undo_detail(con, work, "title")


def test_undo_wins_over_a_file_that_already_has_the_new_name(con, add, edit, book, scan):
    work = add()
    edit(work, title="Quiet Lake")
    con.execute("UPDATE copy SET title = 'Quiet Lake'")
    scan()
    edits.undo_detail(con, work, "title")
    scan()
    assert book(work)[0] == "Harbor" and edits.changes(con) == []


def test_a_corrected_author_replaces_the_old_one_in_the_series_too(con, add, edit):
    work = add()
    done = edit(work, authors="Bo Roe")
    def people():
        return [row[0] for row in con.execute("SELECT p.name FROM series_person s JOIN person p ON p.id = s.person_id")]
    assert people() == ["Roe, Bo"]
    edits.take_back(con, done.change)
    assert people() == ["Doe, Ann"]
