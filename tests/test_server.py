import _thread
import re
import socket
import threading
import urllib.request
from dataclasses import replace
from pathlib import Path

import pytest

from epub_recommender import config, db, restore, server
from epub_recommender.errors import AppError


@pytest.fixture
def settings():
    return config.load(Path(__file__).parents[1] / "config" / "config.example.toml")


def test_real_server_opens_the_page_and_exit_stops_it(monkeypatch, settings, tmp_path):
    seen = {}

    def reader(url):
        try:
            page = urllib.request.urlopen(url, timeout=5).read().decode()
            with pytest.raises(AppError, match="Press Exit"):  # also when no page is being made
                restore.restore(tmp_path / "library.db", backup)
            token = re.search(r'name="launch-token" content="([^"]+)"', page)[1]
            headers = {"Origin": url.rstrip("/"), "X-Launch-Token": token}
            urllib.request.urlopen(urllib.request.Request(url + "exit", b"", headers), timeout=5)
            seen["url"], seen["token"] = url, token
        except BaseException:
            _thread.interrupt_main()  # stop the server, so the test fails instead of hanging
            raise

    monkeypatch.setattr(server.webbrowser, "open", lambda url: threading.Thread(target=reader, args=[url]).start())
    db.migrate(tmp_path / "library.db")
    backup = db.backup(tmp_path / "library.db", 1)
    server.serve(settings, tmp_path / "library.db")
    assert seen["url"].startswith("http://127.0.0.1:")
    assert len(seen["token"]) >= 32
    with pytest.raises(OSError):
        urllib.request.urlopen(seen["url"], timeout=2)


def test_port_in_use_explains_the_fix(settings, tmp_path):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        with pytest.raises(AppError, match="already in use"):
            port = taken.getsockname()[1]
            server.serve(replace(settings, app=replace(settings.app, port=port)), tmp_path / "library.db")
