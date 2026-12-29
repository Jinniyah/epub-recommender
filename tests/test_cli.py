from pathlib import Path

import pytest

from epub_recommender import config, server
from epub_recommender.cli import main


def test_running_without_a_command_opens_the_app(monkeypatch):
    settings = config.load(Path(__file__).parents[1] / "config" / "config.example.toml")
    monkeypatch.setattr(config, "load", lambda: settings)
    started = []
    monkeypatch.setattr(server, "serve", lambda port, open_browser: started.append((port, open_browser)))
    assert main([]) == 0
    assert main(["serve", "--no-browser"]) == 0
    assert started == [(0, True), (0, False)]


def test_unknown_command_is_an_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["no-such-command"])
    assert stopped.value.code == 2
