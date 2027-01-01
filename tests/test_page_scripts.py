"""What only static/base.js knows, tried in a real browser with the demo library."""
import os
import threading

import browser
import pytest
from werkzeug.serving import make_server

from epub_recommender import demo
from epub_recommender.pages import add_pages
from epub_recommender.web import create_app


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    program = browser.edge()
    if not program and not os.environ.get("CI"):
        pytest.skip("Microsoft Edge isn't on this PC, so the page scripts can't be tried")
    assert program, "the automatic checks must try the page scripts, and need Microsoft Edge for that"
    folder = tmp_path_factory.mktemp("demo")
    demo.build(folder)
    server = make_server("127.0.0.1", 0, lambda *request: app(*request), threaded=True)
    app = create_app(server.server_port, "pretend-token", on_exit=lambda: None, covers=folder / "covers")
    add_pages(app, demo.settings(folder), folder / "demo.db", demo.no_ai, folder / "covers", folder / "wishes.csv")
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        with browser.browsing(program, f"http://127.0.0.1:{server.server_port}") as page:
            yield page
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def message(page):
    return page.js("document.getElementById('bar').hidden ? null : document.getElementById('message').textContent")


def focused(page):
    return page.js("document.activeElement.id")


def saved_status(page):
    """What the app itself says now, whatever the dropdown shows."""
    return page.js("""fetch("/books/1").then((answer) => answer.text())
                   .then((text) => new DOMParser().parseFromString(text, "text/html").getElementById("status-1").dataset.now)""")


def test_the_message_bar_says_what_was_done_and_undo_takes_it_back(page):
    page.open("/wish-list")
    page.click("form[data-post='/wish-list'] [name=title]")
    page.type("Quillet")
    page.press("Enter")
    page.wait("document.getElementById('message').textContent.includes('Quillet')")
    assert message(page) == "“Quillet” is on your wish list."
    assert "Quillet" in page.js("document.querySelector('main').innerText")
    page.click("#undo")
    page.wait("document.getElementById('message').textContent === 'Undone.'")
    assert "Quillet" not in page.js("document.querySelector('main').innerText")
    assert page.js("document.getElementById('undo').hidden")
    page.click("#close-bar")
    assert message(page) is None


def test_the_panel_takes_the_keyboard_and_gives_it_back(page):
    page.open("/series/1")
    page.click("#mark-read")
    page.wait("document.getElementById('panel').open")
    assert page.js("document.getElementById('panel').contains(document.activeElement)")
    page.press("Escape")
    page.wait("!document.getElementById('panel').open")
    assert focused(page) == "mark-read"


def test_leaving_with_unsaved_changes_asks_first(page):
    title = "document.querySelector('form[data-guard] [name=title]').value"
    asking = "document.getElementById('panel').open && document.getElementById('panel-title').textContent === 'Leave without saving?'"
    page.open("/books/1/edit")
    page.click("form[data-guard] [name=title]")
    page.type("Zarrow")
    page.click("header a[href='/tbr']")
    page.wait(asking)
    page.click("#panel [data-close]")
    page.wait("!document.getElementById('panel').open")
    assert page.js("location.pathname") == "/books/1/edit" and "Zarrow" in page.js(title)
    page.click("header a[href='/tbr']")
    page.wait(asking)
    page.click("#panel [data-leave]")
    page.wait("location.pathname === '/tbr' && document.readyState === 'complete'")
    page.open("/books/1/edit")
    assert "Zarrow" not in page.js(title)
    page.click("header a[href='/tbr']")  # nothing was changed, so nothing is asked
    page.wait("location.pathname === '/tbr' && document.readyState === 'complete'")


def test_arrowing_through_the_reading_dropdown_saves_nothing_until_enter(page):
    page.open("/books/1")
    shown, now = "document.getElementById('status-1').value", saved_status(page)
    page.js("document.getElementById('status-1').focus()")
    page.press("ArrowDown")
    page.wait("document.getElementById('message').textContent.startsWith('Press Enter to choose')")
    page.press("ArrowDown")
    assert page.js(shown) != now and saved_status(page) == now
    page.press("Escape")
    assert page.js(shown) == now and message(page) == "Nothing was changed."
    page.press("ArrowDown")
    chosen = page.js(shown)
    assert chosen != now and saved_status(page) == now
    page.press("Enter")
    page.wait("!document.getElementById('undo').hidden")
    assert saved_status(page) == chosen and focused(page) == "status-1"


def test_a_book_read_elsewhere_is_saved_first_and_then_the_ai_is_asked(page):
    page.open("/my-reading")
    page.click("#add-elsewhere")
    page.wait("document.getElementById('panel').open")
    shown = "document.querySelector('.when-read').checkVisibility()"
    assert page.js(shown)
    page.click(".elsewhere [value=reading]")
    assert not page.js(shown)  # no finish date for a book in progress
    page.click(".elsewhere [value=read]")
    for name, text in (("title", "Zarrow"), ("author", "Ann Doe")):
        page.click(f".elsewhere [name={name}]")
        page.type(text)
    page.press("Enter")
    page.wait("document.getElementById('message').textContent.includes('no AI')")  # the demo's answer to the second question
    assert "“Zarrow” is in “My reading”. But the AI hasn't described it" in message(page)
    assert not page.js("document.getElementById('panel').open") and "Zarrow" in page.js("document.querySelector('main').innerText")
    page.click("#undo")
    page.wait("document.getElementById('message').textContent === 'Undone.'")
    assert "Zarrow" not in page.js("document.querySelector('main').innerText")


def test_a_problem_in_the_panel_is_said_there_and_an_owned_book_is_asked_about(page):
    page.open("/my-reading")
    page.click("#add-elsewhere")
    page.wait("document.getElementById('panel').open")
    for name, text in (("title", "A Troll in the Teapot Room"), ("author", "Orsolya Finchmere"), ("date", "2/30/2001")):
        page.click(f".elsewhere [name={name}]")
        page.type(text)
    page.press("Enter")
    page.wait("!document.getElementById('panel-error').hidden")
    assert "isn't a date" in page.js("document.getElementById('panel-error').textContent")
    page.js("document.querySelector('.elsewhere [name=date]').value = ''")
    page.click(".elsewhere .button.main")
    page.wait("document.getElementById('panel-title').textContent === 'You own this book'")
    page.press("Escape")
    page.wait("!document.getElementById('panel').open")


def test_saying_why_after_giving_up_works_from_the_message_bar(page):
    page.open("/books/5")
    page.click("#do-didnt_finish")
    page.wait("!!document.querySelector('#more [data-open]')")
    page.click("#more [data-open]")
    page.wait("document.getElementById('panel').open")
    page.click("#panel .tap")
    page.click("#panel .button.main")
    page.wait("document.getElementById('message').textContent.startsWith('Saved why')")
    page.click("#undo")
    page.wait("document.getElementById('message').textContent === 'Undone.'")


def test_a_switch_works_at_once_and_undo_puts_it_back(page):
    page.open("/series/1")
    page.click("#any-order")
    page.wait("document.getElementById('message').textContent.startsWith('The app can suggest any')")
    assert page.js("document.getElementById('any-order').checked") and page.js("document.activeElement.id") == "any-order"
    page.click("#undo")
    page.wait("document.getElementById('message').textContent.startsWith('The app goes by')")
    assert not page.js("document.getElementById('any-order').checked")


def test_a_description_that_was_opened_stays_open_after_a_change(page):
    page.open("/books/3")  # the last book of a series that wasn't started
    page.click(".hidden-text summary")
    page.wait("document.querySelector('.hidden-text').open")
    page.click("#do-tbr")
    page.wait("document.getElementById('message').textContent.includes('TBR')")
    assert page.js("document.querySelector('.hidden-text').open")
