import json

import pytest
from builders import add_copy, make_libib_csv

from epub_recommender import libib
from epub_recommender.config import Libib
from epub_recommender.errors import AppError

SETTINGS = {"skip_tags": ("deleted", "removed"), "include_tags": {"physical": True, "kindle": False},
            "physical_format_tags": ("paperback", "hardback", "paperback - new"),
            "condition_tags": ("new", "used", "used - like new")}


def book(**values):
    return {"title": "Harbor", "creators": "Ann Doe", "first_name": "Ann", "last_name": "Doe",
            "tags": "paperback, used - like new", "added": "2020-01-02"} | values


@pytest.fixture
def load(con, tmp_path):
    def run(*rows, **settings):
        path = make_libib_csv(tmp_path / "export.csv", rows)
        return libib.import_export(con, Libib(str(path), **SETTINGS | settings))
    return run


@pytest.fixture
def copies(con):
    return lambda: con.execute("SELECT * FROM copy ORDER BY id").fetchall()


def test_every_row_is_kept_as_it_is(con, load):
    result = load(book(tags="digital, kindle", notes="Found in: Big Book", status=" Abandoned", rating="3.5"))
    data = json.loads(con.execute("SELECT data FROM libib_row").fetchone()[0])
    assert (data["notes"], data["status"], data["rating"]) == ("Found in: Big Book", "Abandoned", "3.5")
    assert (result.rows, result.present) == (1, 0)


def test_only_physical_books_become_copies(load, copies):
    load(book(), book(tags="digital, kindle"), book(tags="audiobook, chirp"), book(tags=""))
    [row] = copies()
    assert (row["medium"], row["format"], row["condition"], row["status"]) == (
        "physical", "paperback", "used - like new", "present")
    assert (row["title"], row["author"], row["title_source"], row["added_on"]) == (
        "Harbor", "Doe, Ann", "libib", "2020-01-02")
    assert (row["path"], row["libib_id"]) == (None, "1")


@pytest.mark.parametrize("tags,form,condition", [
    ("Hardback, used, used - like new", "hardback", "used - like new"),
    ("paperback - new", "paperback", "new"),
    ("paperback", "paperback", None),
])
def test_format_and_condition_come_from_the_tags(load, copies, tags, form, condition):
    load(book(tags=tags))
    assert (copies()[0]["format"], copies()[0]["condition"]) == (form, condition)


@pytest.mark.parametrize("tag", ["deleted", "Removed"])
def test_deleted_books_are_kept_as_withdrawn(load, copies, tag):
    result = load(book(tags=f"paperback, {tag}"))
    assert (result.present, result.withdrawn, copies()[0]["status"]) == (0, 1, "withdrawn")


@pytest.mark.parametrize("notes,number", [
    ("Lantern 01", 1), ("Lantern Book 3", 3), ("The Lantern Book #2.5", 2.5), ("Lantern", None), ("", None),
    ("Lantern Series -- Book 8\nThe jacket is torn, 1999", 8), ("Found in: Lantern 01", None), ("Lantern 1999", None),
    ("Lantern part 1 of 3", None), ("Lantern Book #?", None), ("Lantern 7-2", None),
])
def test_series_number_is_read_from_the_note_and_never_guessed(load, copies, notes, number):
    load(book(group="Lantern", notes=notes))
    assert (copies()[0]["series"], copies()[0]["series_number"]) == ("Lantern", number)


@pytest.mark.parametrize("notes", ["Lantern Books 1-3", "Lantern Books 1 - 3\nThree stories", "Lantern 01 & 03"])
def test_a_set_keeps_its_first_and_last_number(load, copies, notes):
    load(book(group="Lantern", notes=notes))
    assert (copies()[0]["series_number"], copies()[0]["series_last_number"]) == (1, 3)


@pytest.mark.parametrize("creators,last_name,author", [
    ("Ann B. Doe", "Doe", "Doe, Ann B."),
    ("Ann Le Doe", "Le Doe", "Le Doe, Ann"),
    ("A. B. Doe, Jr.", "Jr.", "Doe Jr., A. B."),
    ("Ann Doe, Bo C. Roe", "Doe", "Doe, Ann; Roe, Bo C."),
    ("Ann Doe & Bo Roe", "Roe", "Doe, Ann; Roe, Bo"),
    ("Homer", "Homer", "Homer"),
    ("", "", None),
])
def test_the_author_is_the_full_name_and_co_authors_are_kept(load, copies, creators, last_name, author):
    load(book(creators=creators, first_name="Ann", last_name=last_name))
    assert copies()[0]["author"] == author


@pytest.mark.parametrize("title,group,plain", [
    ("Plumwick (Lantern)", "Lantern", "Plumwick"),
    ("Plumwick (Lantern, Book 2)", "", "Plumwick"),
    ("Plumwick (Known Series)", "", "Plumwick"),
    ("Plumwick (Lantern) (Volume 1)", "Lantern", "Plumwick"),
    ("Plumwick: A Lantern Novel", "", "Plumwick"),
    ("Plumwick: Book Three of Lantern", "", "Plumwick"),
    ("Plumwick: The Long Way Home (Book 4)", "", "Plumwick: The Long Way Home"),
    ("Plumwick (Volume 2)", "", "Plumwick (Volume 2)"),
    ("Plumwick (Three Ships)", "", "Plumwick (Three Ships)"),
    ("Lantern (Lantern, Book 2)", "Lantern", "Lantern (Lantern, Book 2)"),
    ("Plumwick: Books 1-3", "", "Plumwick: Books 1-3"),
    ("Plumwick: Book 1-3", "", "Plumwick: Book 1-3"),
    ("Quillet Adventure series: The Tin Orchard, Part 2", "", "Quillet Adventure series: The Tin Orchard, Part 2"),
    ("The Quillet Saga: The Tin Orchard, Book Two", "", "The Quillet Saga: The Tin Orchard, Book Two"),
    ("The Tin Orchard: Book Two of the Quillet Saga", "", "The Tin Orchard"),
])
def test_only_a_series_name_is_taken_off_the_title(con, load, copies, title, group, plain):
    add_copy(con, path="x.epub", series="The Known Series")
    load(book(title=title, group=group))
    assert copies()[1]["title"] == plain


def test_description_is_sanitized(load, copies):
    load(book(description="Calm.<script>x()</script>"))
    assert (copies()[0]["blurb"], copies()[0]["blurb_source"]) == ("Calm.", "libib")


def test_importing_again_updates_the_same_copies(con, load, copies):
    load(book(), book(title="Second"))
    before = [row["id"] for row in copies()]
    con.execute("UPDATE copy SET title = 'Mine', title_source = 'manual' WHERE id = ?", before[:1])
    load(book(title="Changed", tags="hardback"), book(title="Second", tags="paperback, deleted"))
    assert [row["id"] for row in copies()] == before
    assert [(row["title"], row["format"], row["status"]) for row in copies()] == [
        ("Mine", "hardback", "present"), ("Second", "paperback", "withdrawn")]


def test_a_book_no_longer_in_the_export_is_missing_and_can_come_back(load, copies):
    load(book(), book(title="Second"))
    result = load(book())
    assert (result.missing, copies()[1]["status"]) == (1, "missing")
    load(book(), book(title="Second"))
    assert copies()[1]["status"] == "present"


@pytest.mark.parametrize("content", [None, "", "a,b\n1,2\n", "id,title\n"])
def test_a_file_that_isnt_an_export_changes_nothing(con, load, copies, tmp_path, content):
    load(book())
    path = tmp_path / "other.csv"
    if content is not None:
        path.write_text(content)
    with pytest.raises(AppError):
        libib.import_export(con, Libib(str(path), **SETTINGS))
    assert copies()[0]["status"] == "present"


def test_an_export_with_a_repeated_id_changes_nothing(load, copies):
    load(book())
    with pytest.raises(AppError, match="same book ID twice"):
        load(book(id="7"), book(id="7", title="Second"))
    assert [row["title"] for row in copies()] == ["Harbor"]


def test_a_tag_that_isnt_supported_yet_is_refused_and_not_ignored(load):
    with pytest.raises(AppError, match="kindle"):
        load(book(), include_tags={"physical": True, "kindle": True})
