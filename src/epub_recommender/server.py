"""Starts and stops the local web server."""
from __future__ import annotations

import _thread
import secrets
import socket
import threading
import webbrowser

import waitress

from .errors import AppError
from .web import HOST, create_app


def serve(port: int, open_browser: bool = True) -> None:
    """Run until Exit or Ctrl+C. Port 0 picks a free one."""
    # Bound here, not by waitress, because the Host check needs to know the port first.
    with socket.socket() as sock:
        try:
            sock.bind((HOST, port))
        except OSError:
            raise AppError(f"Port {port} is already in use. Close the other program, or set port = 0 "
                           "in your settings to pick a free one.") from None
        port = sock.getsockname()[1]
        app = create_app(port, secrets.token_urlsafe(32), on_exit=_stop_soon)
        server = waitress.create_server(app, sockets=[sock], threads=4, ident=None)
        url = f"http://{HOST}:{port}/"
        print(f"The recommender is running at {url}\nUse Exit on the page, or Ctrl+C here, to stop it.", flush=True)
        if open_browser:
            webbrowser.open(url)
        server.run()  # returns on Ctrl+C
        server.close()


def _stop_soon() -> None:
    """The same as Ctrl+C, half a second later so the page gets its answer first."""
    threading.Timer(0.5, _thread.interrupt_main).start()
