import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import names, people
from epub_recommender.common.csv_files import read_csv, write_csv
from epub_recommender.errors import AppError


@pytest.fixture
def path(tmp_path):
    return tmp_path / "authors.csv"


@pytest.fixture
def books(con):
    def add(author, count=1, title="Harbor"):
        for _ in range(count):
            number = con.execute("SELECT count(*) FROM copy").fetchone()[0]
            add_copy(con, path=f"{number}.epub", author=author, title=title)
    return add


@pytest.fixture
def edit(con, path):
    """Change one row of the list as a person would, then scan again."""
    def change(name, **cells):
        rows = read_csv(path)
        [row] = [row for row in rows if row[people.NAME] == name]
        row.update({getattr(people, column): value for column, value in cells.items()})
        write_csv(path, people.COLUMNS, rows)
        people.apply_edits(con, path)
        return people.update_list(con, path)
    return change


def listed(path):
    return {row[people.NAME]: row for row in read_csv(path)}


def test_every_author_is_listed_once_by_the_most_used_spelling(con, path, books):
    books("Doe, A. B.", 2)
    books("A.B. Doe")
    books("Ann Poe and Bo Roe, Unknown")
    assert people.update_list(con, path) == 0
    assert {name: row[people.BOOKS] for name, row in listed(path).items()} == {
        "Doe, A. B.": "3", "Poe, Ann": "1", "Roe, Bo": "1"}


def test_a_look_alike_is_asked_about_and_never_joined_by_itself(con, path, books):
    books("Doe, Anna", 2)
    books("Doe, Ana")
    books("Doe, Anna Maria")
    books("Roe, Bo")
    assert people.update_list(con, path) == 2
    rows = listed(path)
    assert (rows["Doe, Ana"][people.SUGGESTION], rows["Doe, Anna Maria"][people.SUGGESTION]) == ("Doe, Anna",) * 2
    assert list(rows)[-1] == "Roe, Bo"  # the ones to answer come first
    assert names.find_person(con, "Doe, Ana") != names.find_person(con, "Doe, Anna")


def test_yes_joins_the_names_and_their_works(con, path, books, edit):
    books("Doe, Anna", 2)
    books("Doe, Ana")
    people.update_list(con, path)
    one, other = names.find_person(con, "Doe, Ana"), names.find_person(con, "Doe, Anna")
    shared, own = add_work(con), add_work(con)
    for work, person in ((shared, one), (shared, other), (own, one)):
        add_row(con, "work_author", work_id=work, person_id=person)
    assert edit("Doe, Ana", ANSWER="Yes") == 0
    assert listed(path)["Doe, Ana"][people.PREFERRED] == "Doe, Anna"
    assert [tuple(row) for row in con.execute("SELECT work_id, person_id FROM work_author ORDER BY 1")] == [
        (shared, other), (own, other)]


def test_no_is_remembered_even_when_an_alias_is_added_later(con, path, books, edit):
    books("Doe, Anna", 2)
    books("Doe, Ana")
    books("Poe, Cy")
    people.update_list(con, path)
    assert edit("Doe, Ana", ANSWER="no") == 0
    assert people.update_list(con, path) == 0
    assert edit("Doe, Ana", PREFERRED="Poe, Cy") == 0


def test_no_on_a_joined_name_separates_it_again(con, path, books, edit):
    books("Doe, Anna", 2)
    books("Doe, Ana")
    people.update_list(con, path)
    edit("Doe, Ana", ANSWER="yes")
    assert edit("Doe, Ana", ANSWER="no") == 0
    assert listed(path)["Doe, Ana"][people.PREFERRED] == "Doe, Ana"


def test_a_pen_name_is_joined_by_typing_the_preferred_name(con, path, books, edit):
    books("Doe, Ana")
    books("Roe, Ben")
    people.update_list(con, path)
    edit("Roe, Ben", PREFERRED="Doe, Ana")
    assert names.find_person(con, "Ben Roe") == names.find_person(con, "Ana Doe")


def test_a_new_preferred_name_applies_to_every_spelling(con, path, books, edit):
    books("Doe, Anna", 2)
    books("Doe, Ana")
    people.update_list(con, path)
    edit("Doe, Ana", ANSWER="yes")
    edit("Doe, Ana", PREFERRED="Doe, Annabel")
    assert {row[people.PREFERRED] for row in listed(path).values()} == {"Doe, Annabel"}
    edit("Doe, Anna", PREFERRED="Doe, ANNABEL")  # only the way it's written
    assert {row[people.PREFERRED] for row in listed(path).values()} == {"Doe, ANNABEL"}


@pytest.mark.parametrize("cells,message", [({"ANSWER": "maybe"}, "yes or no"), ({"PREFERRED": "Do?, Ana"}, "CSV UTF-8")])
def test_an_unclear_edit_changes_nothing(con, path, books, edit, cells, message):
    books("Doe, Ana")
    books("Roe, Ben")
    people.update_list(con, path)
    with pytest.raises(AppError, match=message):
        edit("Roe, Ben", **cells)
    assert names.find_person(con, "Do?, Ana") is None


def test_authors_without_books_leave_the_list_but_keep_their_other_names(con, path, books, edit):
    books("Doe, Ana")
    books("Roe, Ben")
    books("Poe, Cy")
    people.update_list(con, path)
    edit("Roe, Ben", PREFERRED="Doe, Ana")
    con.execute("DELETE FROM copy WHERE author <> 'Doe, Ana'")
    people.update_list(con, path)
    assert set(listed(path)) == {"Doe, Ana", "Roe, Ben"}
