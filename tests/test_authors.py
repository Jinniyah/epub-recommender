import pytest

from epub_recommender.common.authors import split_authors


@pytest.mark.parametrize("text,names", [
    ("Doe, Ann", ["Doe, Ann"]),
    ("Doe, Ann; Roe, Bo;", ["Doe, Ann", "Roe, Bo"]),
    ("Ann Doe and Bo C. Roe, Unknown", ["Doe, Ann", "Roe, Bo C."]),
    ("Doe, Bo Doe & Ann", ["Doe, Bo", "Doe, Ann"]),
    ("Ann Doe", ["Ann Doe"]),
    ("Homer, Unknown", ["Homer"]),
    ("Unknown, Homer", ["Homer"]),
    ("Unknown, Unknown", []),
    ("Doe, Jr., A. B.", ["Doe, Jr., A. B."]),
    ("Press, Sand&Stone", ["Press, Sand&Stone"]),
])
def test_one_name_for_each_author(text, names):
    assert split_authors(text) == names
