import _thread
import re
import socket
import threading
import urllib.request

import pytest

from epub_recommender import server
from epub_recommender.errors import AppError


def test_real_server_opens_the_page_and_exit_stops_it(monkeypatch):
    seen = {}

    def reader(url):
        try:
            page = urllib.request.urlopen(url, timeout=5).read().decode()
            token = re.search(r'name="launch-token" content="([^"]+)"', page)[1]
            headers = {"Origin": url.rstrip("/"), "X-Launch-Token": token}
            urllib.request.urlopen(urllib.request.Request(url + "exit", b"", headers), timeout=5)
            seen["url"], seen["token"] = url, token
        except BaseException:
            _thread.interrupt_main()  # stop the server, so the test fails instead of hanging
            raise

    monkeypatch.setattr(server.webbrowser, "open", lambda url: threading.Thread(target=reader, args=[url]).start())
    server.serve(0)
    assert seen["url"].startswith("http://127.0.0.1:")
    assert len(seen["token"]) >= 32
    with pytest.raises(OSError):
        urllib.request.urlopen(seen["url"], timeout=2)


def test_port_in_use_explains_the_fix():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        with pytest.raises(AppError, match="already in use"):
            server.serve(taken.getsockname()[1])
