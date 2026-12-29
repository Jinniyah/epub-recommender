import logging

import pytest

from epub_recommender import db, logs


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
