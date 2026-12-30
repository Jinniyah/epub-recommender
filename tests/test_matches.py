import pytest
from builders import add_copy, add_row

from epub_recommender import catalog, matches, names
from epub_recommender.common.csv_files import read_csv, write_csv
from epub_recommender.errors import AppError


@pytest.fixture
def path(tmp_path):
    return tmp_path / "matches.csv"


@pytest.fixture
def add(con):
    def run(title, author="Doe, Ann", **values):
        number = con.execute("SELECT count(*) FROM copy").fetchone()[0]
        return add_copy(con, **{"path": f"{number}.epub", "title": title, "title_source": "filename",
                                "author": author} | values)
    return run


@pytest.fixture
def scan(con, path):
    """What a scan does with the list. Returns the number of open questions."""
    def run():
        matches.apply_edits(con, path)
        return matches.update_list(con, path, catalog.update_works(con).unsure)
    return run


@pytest.fixture
def answer(path, scan):
    """Answer every question as a person would, then scan again."""
    def run(text):
        write_csv(path, matches.COLUMNS, [row | {matches.ANSWER: text} for row in read_csv(path)])
        return scan()
    return run


def works(con):
    return con.execute("SELECT count(DISTINCT work_id) FROM copy").fetchone()[0]


def test_almost_equal_titles_are_joined_only_after_a_yes(con, add, path, scan, answer):
    add("Quiet Lake", series="Lantern", series_number=1, collection="Shelf")
    add("Quiet Lakes")
    assert (scan(), works(con)) == (1, 2)
    [row] = read_csv(path)
    assert [row[name] for name in matches.COLUMNS] == [
        "Doe, Ann", "Quiet Lake", "Lantern #1 (Shelf)", "Quiet Lakes", "No series (Kindle)", ""]
    assert (answer("Yes"), works(con)) == (0, 1)
    assert read_csv(path)[0][matches.ANSWER] == "yes"
    assert (scan(), works(con)) == (0, 1)


def test_a_no_isnt_asked_again(con, add, scan, answer):
    add("Quiet Lake")
    add("Quiet Lakes")
    scan()
    assert (answer("no"), works(con)) == (0, 2)
    add("Quiet Lake")
    assert scan() == 0


def test_a_cleared_answer_separates_the_books_and_asks_again(con, add, scan, answer):
    add("Quiet Lake")
    add("Quiet Lakes")
    scan()
    answer("yes")
    assert (answer(""), works(con)) == (1, 2)


@pytest.mark.parametrize("text,count", [("yes", 1), ("no", 3)])
def test_copies_with_different_numbers_wait_for_an_answer(con, add, path, scan, answer, text, count):
    add("Quiet", series="Lantern", series_number=1)
    add("Quiet", series="Lantern", series_number=2)
    add("Quiet", series="Lantern", series_number=3, series_last_number=5)
    assert (scan(), works(con)) == (1, 3)
    [row] = read_csv(path)
    assert (row[matches.FOUND], row[matches.OTHER_FOUND]) == ("Lantern #1 (Kindle)", "Lantern #2 (Kindle); Lantern #3-5 (Kindle)")
    assert (answer(text), works(con)) == (0, count)


def test_an_answer_still_counts_after_a_pen_name_is_added(con, add, scan, answer):
    add("Quiet Lake", "Roe, Ben")
    add("Quiet Lakes", "Roe, Ben")
    scan()
    answer("yes")
    names.merge_people(con, names.find_person(con, "Roe, Ben"), names.add_person(con, "Doe, Ann"))
    assert (scan(), works(con)) == (0, 1)
    assert (answer("no"), works(con)) == (0, 2)  # and it can still be changed
    assert con.execute("SELECT count(*) FROM match_decision").fetchone()[0] == 1


def test_two_books_by_the_same_two_authors_are_asked_about_once(add, scan):
    add("Quiet Lake", "Doe, Ann; Roe, Ben")
    add("Quiet Lakes", "Doe, Ann; Roe, Ben")
    assert scan() == 1


def test_open_questions_come_first(add, path, scan, answer):
    add("Quiet Lake", "Doe, Ann")
    add("Quiet Lakes", "Doe, Ann")
    scan()
    answer("no")
    add("Loud Hill", "Roe, Ben")
    add("Loud Hills", "Roe, Ben")
    assert scan() == 1
    assert [row[matches.AUTHOR] for row in read_csv(path)] == ["Roe, Ben", "Doe, Ann"]


def test_an_unclear_answer_saves_nothing(con, add, scan, answer):
    add("Quiet Lake")
    add("Quiet Lakes")
    scan()
    with pytest.raises(AppError, match="\"Quiet Lake\" in the match list must be yes or no"):
        answer("perhaps")
    assert con.execute("SELECT count(*) FROM match_decision").fetchone()[0] == 0


def test_a_libib_row_finds_its_book_by_the_title_of_any_copy(con, add, scan, answer):
    add("Quiet Lake")
    add("Quiet Lakes")
    scan()
    answer("yes")
    for title in ("Quiet Lake", "Quiet Lakes"):
        add_row(con, "libib_row", libib_id=title,
                data=f'{{"title": "{title}", "creators": "Ann Doe", "last_name": "Doe"}}')
    scan()
    assert con.execute("SELECT count(work_id) FROM libib_row").fetchone()[0] == 2
