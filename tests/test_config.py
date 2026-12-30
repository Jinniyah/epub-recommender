from pathlib import Path

import pytest

from epub_recommender.config import load
from epub_recommender.errors import AppError

EXAMPLE = Path(__file__).parents[1] / "config" / "config.example.toml"
MINIMAL = r"""
[library]
root = 'F:\Books'
[[sources]]
label = "Main"
path = 'Ebooks'
type = "ebook"
role = "normal"
collection = "Kindle"
"""


@pytest.fixture
def load_text(tmp_path):
    def write_and_load(text, encoding="utf-8"):
        path = tmp_path / "config.local.toml"
        path.write_text(text, encoding=encoding)
        return load(path)
    return write_and_load


def test_the_example_config_is_valid_and_fully_read():
    config = load(EXAMPLE)
    sources = {source.label: source for source in config.sources}
    assert sources["Cleaned"].role == "cleaned"
    assert sources["Cleaned"].skip_dirs == ("Originals", "Strict")
    assert sources["Cleaned"].skip_name_patterns == ("*_cln_ERROR*",)
    assert sources["AI audiobooks"].layout == "folder_per_book"
    assert not sources["Second collection"].enabled
    assert config.libib.include_tags["physical"] and not config.libib.include_tags["kindle"]
    assert "deleted" in config.libib.skip_tags
    assert "heavy politics" in config.preferences.turn_offs
    assert (config.llm.provider, config.llm.monthly_budget_usd) == ("openai", 10.0)


def test_optional_settings_have_safe_defaults(load_text):
    config = load_text(MINIMAL)
    assert config.sources[0].enabled and config.sources[0].layout == "file_per_book"
    assert (config.app.port, config.app.backups_to_keep, config.app.prefer_cleaned) == (0, 7, False)


def test_file_saved_by_notepad_with_a_bom_is_read(load_text):
    assert load_text(MINIMAL, encoding="utf-8-sig").library.root == r"F:\Books"


def test_missing_file_says_to_copy_the_example(tmp_path):
    with pytest.raises(AppError, match="Copy config.example.toml"):
        load(tmp_path / "config.local.toml")


def test_double_quoted_windows_path_explains_the_fix(load_text):
    with pytest.raises(AppError, match="single quotes"):
        load_text(MINIMAL.replace(r"'F:\Books'", r'"F:\Books"'))


def test_file_in_another_encoding_explains_the_fix(load_text):
    with pytest.raises(AppError, match="UTF-8"):
        load_text(MINIMAL.replace("Main", "Café"), encoding="cp1252")


def test_an_api_key_in_the_config_is_refused_and_never_echoed(load_text):
    with pytest.raises(AppError) as error:
        load_text(MINIMAL + '[llm]\napi_key = "synthetic-secret"\n')
    assert "api_key" in str(error.value) and "synthetic-secret" not in str(error.value)


@pytest.mark.parametrize(("old", "new", "message"), [
    ('collection = "Kindle"', 'collection = "Kindle"\nskip_dir = ["Originals"]', "skip_dir"),  # misspelled
    ('collection = "Kindle"', "", "missing collection"),
    ('collection = "Kindle"', 'collection = "Kindle"\nskip_dirs = "Originals"', "list of texts"),
    ('collection = "Kindle"', 'collection = "Kindle"\nenabled = "false"', "true or false"),
    ('role = "normal"', 'role = "clean"', "one of: normal, cleaned"),
    ("path = 'Ebooks'", r"path = '..\Private'", "inside the library root"),
    ("path = 'Ebooks'", r"path = 'C:\Private'", "inside the library root"),
    ("path = 'Ebooks'", r"path = '\Private'", "inside the library root"),
    ("path = 'Ebooks'", "path = ''", "inside the library root"),
    (r"'F:\Books'", "'Books'", "full path"),
    ("[library]", "[libary]", "libary"),
])
def test_mistakes_in_library_settings_are_refused(load_text, old, new, message):
    with pytest.raises(AppError, match=message):
        load_text(MINIMAL.replace(old, new, 1))


@pytest.mark.parametrize(("extra", "message"), [
    ('[llm]\nprovider = "other"', "one of: openai, gemini"),
    ("[llm]\nmonthly_budget_usd = -1", "0 or more"),
    ("[llm]\nmonthly_budget_usd = nan", "0 or more"),
    ("[llm]\nmonthly_budget_usd = inf", "0 or more"),
    ("[app]\nport = 70000", "between 0 and 65535"),
    ("[app]\nport = true", "whole number"),
    ("[app]\nbackups_to_keep = 0", "1 or more"),
    ('[libib.include_tags]\nphysical = "yes"', "true/false"),
    ('[[sources]]\nlabel = "Main"\npath = "B"\ntype = "ebook"\nrole = "normal"\ncollection = "B"', "own label"),
])
def test_mistakes_in_other_settings_are_refused(load_text, extra, message):
    with pytest.raises(AppError, match=message):
        load_text(MINIMAL + extra)


def test_a_config_without_sources_is_refused(load_text):
    with pytest.raises(AppError, match="at least one"):
        load_text("[library]\nroot = 'F:\\Books'\n")


def test_audiences_and_highest_rating_have_defaults_and_are_checked(load_text):
    preferences = load_text(MINIMAL).preferences
    assert (preferences.audiences, preferences.highest_rating) == (("young adult", "new adult", "adult"), "NC-17")
    for wrong in ('audiences = ["grown-ups"]', "audiences = []", 'highest_rating = "X"'):
        with pytest.raises(AppError, match="audiences|highest_rating"):
            load_text(f"{MINIMAL}\n[preferences]\n{wrong}")
