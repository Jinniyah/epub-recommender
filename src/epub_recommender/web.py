"""The local web page. The security rules of ADR-008 run here, before any feature code."""
from __future__ import annotations

import hmac
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file
from markupsafe import Markup
from werkzeug.exceptions import HTTPException

from .common.sanitize import safe_html
from .details import COVERS, cover_path
from .errors import AppError

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
                               "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}
MESSAGES = {404: "There's no page here. Go back to Home."}


def create_app(port: int, token: str, on_exit: Callable[[], None], covers: Path = COVERS) -> Flask:
    """`token` is new for each launch. Pages carry it, and every change must send it back in a header."""
    app = Flask(__name__)
    app.debug = False  # even if FLASK_DEBUG is set on this PC
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    app.jinja_env.filters["safe_html"] = lambda text: Markup(safe_html(text))
    address = f"{HOST}:{port}"

    @app.before_request
    def guard():
        allowed = request.headers.get("Host") == address
        if request.method not in ("GET", "HEAD"):
            sent = request.headers.get("X-Launch-Token", "")
            allowed = (allowed and request.method == "POST" and request.headers.get("Origin") == f"http://{address}"
                       and hmac.compare_digest(sent.encode(), token.encode()))
        if not allowed:
            return "Forbidden", 403, {"Content-Type": "text/plain"}  # never a page: pages contain the token

    @app.after_request
    def add_headers(response):
        response.headers.update(HEADERS)
        return response

    @app.context_processor
    def page_values():
        return {"token": token}

    def explain(message: str, status: int):
        if request.method == "POST":
            return jsonify(error=message), status
        return render_template("error.html", message=message), status

    @app.errorhandler(AppError)
    def fixable(error: AppError):
        return explain(str(error), 400)

    @app.errorhandler(HTTPException)
    def refused(error: HTTPException):
        return explain(MESSAGES.get(error.code, "That didn't work. Refresh the page and try again."), error.code)

    @app.errorhandler(sqlite3.OperationalError)
    def in_use(error: sqlite3.OperationalError):
        if not error.sqlite_errorname.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
            return unexpected(error)
        what = "That wasn't saved" if request.method == "POST" else "This page can't be shown now"
        return explain(f"{what}, because another program is using the app's data file. Close it, or wait until a scan is "
                       "done, then try again.", 503)

    @app.errorhandler(Exception)
    def unexpected(_error: Exception):
        log.exception("Unexpected error")
        return explain("Something went wrong inside the app. The details are in its log file.", 500)

    @app.get("/covers/<int:copy>")
    def cover(copy: int):
        file = cover_path(covers, copy)
        return send_file(file) if file.is_file() else app.send_static_file("no-cover.svg")

    @app.get("/favicon.ico")
    def favicon():
        return "", 204

    @app.post("/exit")
    def leave():
        on_exit()
        return jsonify(ok=True)

    return app
