"""Starts and stops the local web server."""
from __future__ import annotations

import _thread
import secrets
import socket
import threading
import webbrowser
from contextlib import closing
from pathlib import Path

import waitress

from . import api_keys, db, spending, wish_list
from .common import llm
from .config import Config, Llm
from .details import COVERS
from .errors import AppError
from .page_tools import AskAI
from .pages import add_pages
from .web import HOST, create_app


def serve(settings: Config, database: Path, open_browser: bool = True, demo_ai: AskAI | None = None) -> None:
    """Run until Exit or Ctrl+C. Port 0 picks a free one. Covers and saved lists are beside the database.

    `demo_ai` is only given in the demo. It takes the place of the AI, and every page then says that it's a demo.
    """
    port = settings.app.port
    # Bound here, not by waitress, because the Host check needs to know the port first.
    with socket.socket() as sock:
        try:
            sock.bind((HOST, port))
        except OSError:
            raise AppError(f"Port {port} is already in use. Close the other program, or set port = 0 "
                           "in your settings to pick a free one.") from None
        port = sock.getsockname()[1]
        app = create_app(port, secrets.token_urlsafe(32), on_exit=_stop_soon, covers=database.parent / COVERS.name)
        app.config["DEMO"] = demo_ai is not None
        add_pages(app, settings, database, demo_ai or _ask_ai(settings.llm), database.parent / COVERS.name,
                  database.parent / wish_list.CSV.name)
        server = waitress.create_server(app, sockets=[sock], threads=4, ident=None)
        url = f"http://{HOST}:{port}/"
        print(f"The recommender is running at {url}\nUse Exit on the page, or Ctrl+C here, to stop it.", flush=True)
        if open_browser:
            webbrowser.open(url)
        with closing(db.connect(database)) as held:  # so a restore sees that the app is running, also between two pages
            held.execute("SELECT count(*) FROM sqlite_master").fetchone()
            server.run()  # returns on Ctrl+C
        server.close()


def _ask_ai(ai: Llm) -> AskAI:
    """The key is only read when there is something to ask, so the app also opens without one."""
    def ask(prompt, question, schema):
        provider = llm.connect(ai.provider, api_keys.get(ai.provider), ai.model, **spending.model_for(ai).options)
        return llm.ask(provider, prompt, question, schema)
    return ask


def _stop_soon() -> None:
    """The same as Ctrl+C, half a second later so the page gets its answer first."""
    threading.Timer(0.5, _thread.interrupt_main).start()
