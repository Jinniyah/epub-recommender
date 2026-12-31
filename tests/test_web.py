import pytest
from flask import render_template, render_template_string

from epub_recommender.errors import AppError
from epub_recommender.web import create_app

PORT, TOKEN = 5123, "synthetic-token"
ADDRESS = f"127.0.0.1:{PORT}"
GOOD = {"Host": ADDRESS, "Origin": f"http://{ADDRESS}", "X-Launch-Token": TOKEN}


@pytest.fixture
def exits():
    return []


@pytest.fixture
def app(exits):
    app = create_app(PORT, TOKEN, on_exit=lambda: exits.append(True))
    app.add_url_rule("/", view_func=lambda: render_template("base.html"))  # the real one needs a library
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def test_page_opens_and_carries_the_launch_token(client):
    page = client.get("/", headers={"Host": ADDRESS})
    assert page.status_code == 200 and TOKEN in page.text


@pytest.mark.parametrize("host", ["evil.example", f"evil.example:{PORT}", "127.0.0.1", "127.0.0.1:1", f"{ADDRESS}@evil",
                                  "bad host", ""])
@pytest.mark.parametrize("path", ["/", "/missing", "/static/base.js"])
def test_other_host_names_are_refused_and_never_see_the_token(client, host, path):
    page = client.get(path, headers={"Host": host})
    assert page.status_code in (400, 403) and TOKEN not in page.text


def test_exit_works_from_the_apps_own_page(client, exits):
    assert client.post("/exit", headers=GOOD).status_code == 200
    assert exits == [True]


@pytest.mark.parametrize("change", [
    {"Host": "evil.example"},
    {"Origin": None},
    {"Origin": "null"},
    {"Origin": "http://evil.example"},
    {"Origin": "http://127.0.0.1:1"},
    {"X-Launch-Token": None},
    {"X-Launch-Token": "wrong"},
    {"X-Launch-Token": "wröng"},
])
def test_changes_from_anywhere_else_are_refused(client, exits, change):
    headers = {name: value for name, value in (GOOD | change).items() if value is not None}
    assert client.post("/exit", headers=headers).status_code == 403
    assert exits == []


def test_changes_need_post(client, exits):
    assert client.get("/exit", headers=GOOD).status_code == 405
    assert client.put("/exit", headers=GOOD).status_code == 403
    assert exits == []


@pytest.mark.parametrize("path", ["/", "/missing", "/static/base.js"])
@pytest.mark.parametrize("host", [ADDRESS, "evil.example"])
def test_every_response_has_the_strict_security_headers(client, path, host):
    headers = client.get(path, headers={"Host": host}).headers
    policy = headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "unsafe" not in policy
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("path", ["/", "/missing"])
def test_pages_share_one_stylesheet_and_have_no_styles_of_their_own(client, path):
    page = client.get(path, headers={"Host": ADDRESS}).text
    assert page.count('rel="stylesheet"') == 1 and "<style" not in page and "style=" not in page


def test_the_font_comes_from_the_app_itself_with_its_license(client):
    styles = client.get("/static/base.css", headers={"Host": ADDRESS}).text
    assert "://" not in styles
    assert client.get("/static/fredoka.ttf", headers={"Host": ADDRESS}).status_code == 200
    assert "SIL OPEN FONT LICENSE" in client.get("/static/fredoka-license.txt", headers={"Host": ADDRESS}).text


def test_templates_escape_text_and_sanitize_blurbs(app):
    bad = '<p onclick="x()">Fun <script>steal()</script><a href="javascript:x()">read</a> <b>now</b><img src=x></p>'
    with app.test_request_context():
        assert "<script>" not in render_template_string("{{ text }}", text=bad)
        assert render_template_string("{{ text|safe_html }}", text=bad) == "<p>Fun read <b>now</b></p>"


def test_errors_are_plain_messages_without_internals(app, client, log_file):
    from epub_recommender import logs
    logs.start()

    @app.get("/bug")
    def bug():
        raise RuntimeError("synthetic detail")

    @app.post("/fixable")
    def fixable():
        raise AppError("Do this instead.")

    page = client.get("/bug", headers={"Host": ADDRESS})
    assert page.status_code == 500 and "synthetic detail" not in page.text
    assert "synthetic detail" in log_file.read_text(encoding="utf-8")
    reply = client.post("/fixable", headers=GOOD)
    assert (reply.status_code, reply.json) == (400, {"error": "Do this instead."})


def test_debug_mode_is_off(app, monkeypatch):
    monkeypatch.setenv("FLASK_DEBUG", "1")
    assert not app.debug
    assert not create_app(PORT, TOKEN, on_exit=lambda: None).debug
