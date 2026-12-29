from pathlib import Path

import pytest

from epub_recommender import config, db, server
from epub_recommender.cli import main


def test_running_without_a_command_prepares_the_database_and_opens_the_app(monkeypatch, tmp_path):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "library.db")
    started = []
    monkeypatch.setattr(server, "serve", lambda port, open_browser: started.append((port, open_browser)))
    assert main([]) == 0
    assert main(["serve", "--no-browser"]) == 0
    assert started == [(0, True), (0, False)]
    assert len(list((tmp_path / "backups").iterdir())) == 1  # the second start backed up what the first one made


def test_unknown_command_is_an_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["no-such-command"])
    assert stopped.value.code == 2
