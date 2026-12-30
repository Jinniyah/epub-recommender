import logging

import pytest

from epub_recommender import db, logs, profiles, wishes


@pytest.fixture(autouse=True)
def log_file(tmp_path, monkeypatch):
    """Send every test's log to a temporary file and undo the logging setup afterwards."""
    path = tmp_path / "logs" / "test.log"
    monkeypatch.setattr(logs, "LOG_PATH", path)
    monkeypatch.setattr(logs.start, "__defaults__", (path,))
    monkeypatch.setattr(logs, "_secrets", set())
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield path
    for handler in set(root.handlers) - set(before):
        root.removeHandler(handler)
        handler.close()
    root.setLevel(level)


@pytest.fixture
def con(tmp_path):
    """An empty database with every migration applied."""
    path = tmp_path / "library.db"
    db.migrate(path)
    connection = db.connect(path)
    yield connection
    connection.close()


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
def silent():
    """The wishes in a request that asks for nothing special."""
    empty = {"array": list, "boolean": bool, "string": lambda: wishes.NOT_SAID}
    return {name: empty[field["type"]]() for name, field in wishes.SCHEMA["properties"].items()}
