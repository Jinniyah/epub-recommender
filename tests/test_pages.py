"""The AI is always a pretend one here. Nothing is sent and nothing costs money."""
import html
import json
import re
from datetime import date, timedelta

import pytest
from builders import add_copy, add_row, add_work

from epub_recommender import db, folders, history, names, profiles
from epub_recommender.common.llm import Answer, LLMError, Usage
from epub_recommender.config import App, Config, Libib, Library, Llm, Preferences
from epub_recommender.pages import add_pages
from epub_recommender.web import create_app

PORT, TOKEN = 5123, "synthetic-token"
ADDRESS = f"127.0.0.1:{PORT}"
TODAY = date.today().isoformat()  # the date on this PC, as the app uses
OWN = {"Host": ADDRESS, "Origin": f"http://{ADDRESS}", "X-Launch-Token": TOKEN}


@pytest.fixture
def con(tmp_path):
    db.migrate(tmp_path / "library.db")
    connection = db.connect(tmp_path / "library.db")
    yield connection
    connection.close()


@pytest.fixture
def add(con, profile):
    """Add an owned book. `profile_changes=None` leaves it without a profile."""
    def add(title, author="Doe, Ann", series=None, number=None, *, copies=({},), profile_changes=(), **work):
        with con:
            if series:
                known = con.execute("SELECT id FROM series WHERE name = ?", (series,)).fetchone()
                work |= {"series_id": known[0] if known else names.add_series(con, series), "series_number": number}
            book = add_work(con, title, **work)
            add_row(con, "work_author", work_id=book, person_id=names.add_person(con, author))
            for place, copy in enumerate(copies):
                add_copy(con, work_id=book, path=f"{book}-{place}", **copy)
            if profile_changes is not None:
                add_row(con, "profile", work_id=book, model="pretend", prompt_version=profiles.VERSION,
                        data=json.dumps(profile | dict(profile_changes)))
        return book
    return add


@pytest.fixture
def trial(con, tmp_path, silent):
    """The app, with an AI that understands every request as `app.understood`, and counts the questions."""
    class Trial:
        understood, asked, order, meant, sent, broken = {}, 0, None, "", "", False

        def __init__(self, loved=(), **llm):
            settings = Config(Library("x"), (), Libib(), Preferences(loved_books=loved), Llm(**llm), App())
            app = create_app(PORT, TOKEN, on_exit=lambda: None, covers=tmp_path)
            add_pages(app, settings, tmp_path / "library.db", self.answer, covers=tmp_path, wish_csv=tmp_path / "data" / "wish_list.csv")
            self.client = app.test_client()

        def answer(self, _prompt, question, schema):
            self.asked += 1
            if "hook" in schema["properties"]:
                return Answer(self.described, Usage())
            if "best_first" in schema["properties"]:
                return Answer({"best_first": self.order}, Usage())
            if "reasons" in schema["properties"]:
                self.sent = question
                if self.broken:
                    raise LLMError("The AI service can't be reached.")
                number = next(line.split(".")[0] for line in question.split("\n") if line.endswith(self.meant))
                return Answer({"reasons": [number]}, Usage())
            return Answer(silent | self.understood, Usage())

        def get(self, path):
            return self.client.get(path, headers=OWN)

        def post(self, path, **data):
            return self.client.post(path, headers=OWN, json=data)

        def search(self, request="a tale", choices=None, **understood):
            self.understood = understood
            return self.post("/searches", request=request, **choices or {}).json["go"]

        def titles(self, path):
            return re.findall(r'<h\d class="title" id="title-\d+"><a [^>]*>(.*?)</a></h\d>', self.get(path).text)
    return Trial


@pytest.fixture
def app(trial):
    return trial()


def test_a_request_leads_to_its_own_page_with_cards(app, add):
    add("Harbor Keeper", series="Lantern", number=1)
    page = app.get(app.search("something cozy")).text
    assert "something cozy" in page and "Harbor Keeper" in page and "Ann Doe" in page
    assert "Book 1 of Lantern</a>. This is the only book you own in this series." in page
    assert "A lamp keeper counts lamps." in page


def test_scores_have_a_name_a_number_and_words(app, add, profile):
    scores = profile["scores"] | {"violence": {"why": "", "value": 2}, "romance": {"why": "", "value": 1}}
    add("Harbor", profile_changes={"scores": scores, "romance_pairing": [{"pairing": "M/F", "role": "side plot"}]})
    page = " ".join(app.get(app.search()).text.split())
    assert "<dt>Violence</dt>" in page and "<strong>2 of 3</strong> on the page" in page
    assert "<strong>1 of 3</strong> minor subplot, M/F (side plot)" in page
    assert "PG-13" in page and "because of violence 2 of 3" in page


def test_a_book_the_ai_wasnt_sure_of_says_so(app, add):
    add("Harbor", profile_changes={"confidence": 0.2})
    assert "isn't sure about this book" in app.get(app.search()).text.replace("&#39;", "'")


def test_taking_off_a_word_changes_the_picks_and_undo_brings_them_back(app, add):
    add("Zarrow", profile_changes={"genre_primary": "horror"})
    add("Harbor")
    path = app.search(genres=["horror"])
    assert app.titles(path) == ["Zarrow", "Harbor"]
    done = app.post(path + "/change", take_off="genres:horror").json
    assert "Horror" in done["message"]
    assert app.titles(path) == ["Zarrow", "Harbor"] and "Take off Horror" not in app.get(path).text
    app.post(done["undo"]["url"], **done["undo"]["data"])
    assert "Take off Horror" in app.get(path).text
    assert app.asked == 1  # only the request itself went to the AI


def test_only_the_last_change_is_undone(app, add):
    add("Harbor", copies=[{"medium": "physical"}])
    add("Quillet")
    path = app.search()
    app.post(path + "/change", choices={"format": "paper"})
    done = app.post(path + "/change", choices={"version": "cleaned"}).json
    assert app.titles(path) == []
    app.post(done["undo"]["url"], **done["undo"]["data"])
    assert app.titles(path) == ["Harbor"]


def test_the_same_request_starts_again_from_what_the_ai_understood(app, add):
    add("Harbor")
    path = app.search(genres=["horror"])
    app.post(path + "/change", take_off="genres:horror")
    assert "Take off Horror" in app.get(app.search()).text
    assert app.asked == 1


def test_the_readers_own_choices_go_with_the_request(app, add):
    add("Harbor", copies=[{"medium": "audiobook"}], series="Lantern", number=1)
    add("Quillet")
    assert app.titles(app.search(choices={"mode": "new", "format": "audio"})) == ["Harbor"]


@pytest.mark.parametrize("path, data", [
    ("/searches", {"request": 7}), ("/searches", {"request": "a tale", "mode": "sideways"}), ("/searches", {"request": " "}),
    ("/searches/1/change", {"take_off": "genres:horror"}), ("/searches/1/change", {"choices": {"genres": "horror"}}),
    ("/searches/1/change", {"choices": {"format": ["paper"]}}), ("/searches/1/change-back", {"changes": "1"}),
])
def test_what_the_app_doesnt_understand_is_refused_and_costs_nothing(app, path, data):
    app.search()
    assert app.post(path, **data).status_code == 400
    assert app.asked == 1


def test_a_search_that_isnt_there_is_a_missing_page(app):
    assert app.get("/searches/9").status_code == 404
    assert app.post("/searches/9/change", choices={}).status_code == 404


def test_more_books_come_in_the_same_order_without_another_question(app, add):
    titles = [f"Harbor {number}" for number in range(8)]
    for number, title in enumerate(titles):
        add(title, author=f"Doe {number}, Ann")
    path = app.search()
    page = app.get(path).text
    assert "Showing 6 of 8 books" in page and "Show 2 more" in page
    assert app.titles(path) == titles[:6] and app.titles(path + "?pages=2") == titles
    assert "These are all 8 books that fit" in app.get(path + "?pages=2").text
    assert app.asked == 1


def test_every_shown_book_is_logged_once_at_its_first_place(app, add, con):
    books = [add(f"Harbor {number}", author=f"Doe {number}, Ann") for number in range(8)]
    path = app.search()
    for page in (path, path, path + "?pages=2"):
        app.get(page)
    logged = con.execute("SELECT work_id, position FROM event_log WHERE kind = 'shown' ORDER BY id").fetchall()
    assert [tuple(row) for row in logged] == [(book, place) for place, book in enumerate(books, 1)]


@pytest.mark.parametrize("copies, size", [
    ([{}], "Length: novel."),
    ([{"medium": "audiobook", "minutes": 440}], "About 7 hours to listen."),
    ([{"medium": "physical"}], "400 pages, about 10 hours to read."),
])
def test_the_size_comes_from_the_best_source(app, add, con, copies, size):
    work = add("Harbor", copies=copies)
    if copies[0].get("medium") == "physical":
        with con:
            add_row(con, "libib_row", libib_id="1", data=json.dumps({"length": "400"}), work_id=work)
    assert size in app.get(app.search()).text


def test_a_description_from_outside_names_its_source_and_is_only_text(app, add, con):
    work = add("Harbor")
    with con:
        add_row(con, "work_description", work_id=work, source="Open Library", source_key="1", text="Lamps <script>x()</script>")
    page = app.get(app.search()).text
    assert "Description from Open Library" in page and "Lamps &lt;script&gt;" in page


def test_the_cover_of_another_copy_is_used_if_the_offered_one_has_none(app, add, con, tmp_path):
    add("Harbor", copies=[{}, {"medium": "physical"}])
    second = con.execute("SELECT max(id) FROM copy").fetchone()[0]
    (tmp_path / f"{second}.jpg").write_bytes(b"x")
    assert f"/covers/{second}" in app.get(app.search()).text


def test_changes_from_another_site_are_refused(app, add):
    add("Harbor")
    path = app.search(genres=["horror"])
    for headers in (OWN | {"Origin": "http://evil.example"}, OWN | {"X-Launch-Token": "wrong"}):
        assert app.client.post(path + "/change", headers=headers, json={"take_off": "genres:horror"}).status_code == 403
    assert "Take off Horror" in app.get(path).text


def test_the_ai_order_is_used_if_the_reader_turned_it_on(trial, add):
    add("Harbor")
    add("Quillet", author="Roe, Bo")
    app = trial(rerank=True)
    app.order = ["2", "1"]
    path = app.search()
    assert app.titles(path) == app.titles(path) == ["Quillet", "Harbor"]
    assert app.asked == 2  # the request and one order, however often the page is opened


def test_a_huge_page_number_shows_everything_once(app, add):
    add("Harbor")
    path = app.search()
    assert app.titles(path + "?pages=999999999") == ["Harbor"]


def reading(con, work):
    return history.readings(con).get(work, history.Reading())


def undo(app, done):
    return app.post(done["undo"]["url"], **done["undo"]["data"])


def press(app, page, label, **typed):
    """Press a button of a page or of the message bar, or send the form it belongs to."""
    before, _, after = page.partition(f">{label}<")
    assert after, f"no button {label}"
    button = before[before.rindex("<button"):]
    if "data-post" not in button:
        form = before.rindex("<form")
        button = before[form:before.index(">", form)]
    url, sent = re.search(r'data-post="(.+?)"', button)[1], re.search(r"data-(?:send|with)='(.+?)'", button)
    return app.post(url, **(json.loads(sent[1]) if sent else {}) | typed)


def test_read_it_takes_the_book_off_the_picks_and_undo_restores_everything(app, add, con):
    work = add("Harbor")
    add("Quillet", author="Roe, Bo")
    path = app.search()
    done = app.post(f"/books/{work}/status", status="read", search=1).json
    assert reading(con, work) == history.Reading("read", 1, TODAY)
    assert app.titles(path) == ["Quillet"]
    assert "How was it?" in done["more"] and "I don't remember" in done["more"]
    done = press(app, done["more"], "Loved it").json
    done = press(app, done["more"], "Save date", date="2001-02-03").json
    assert reading(con, work) == history.Reading("read", 1, "2001-02-03", 5)
    undo(app, done)
    assert reading(con, work) == history.Reading() and app.titles(path) == ["Harbor", "Quillet"]
    assert undo(app, done).status_code == 400  # a second press changes nothing


def test_a_book_from_long_ago_can_have_no_date(app, add, con):
    work = add("Harbor")
    event = re.search(r"/readings/\d+", app.post(f"/books/{work}/status", status="read").json["more"])[0]
    assert "Date unknown" in app.post(event + "/date", date="").json["more"]
    assert reading(con, work) == history.Reading("read", 1, None)


@pytest.mark.parametrize("day", ["soon", "2001-02-30", (date.today() + timedelta(days=1)).isoformat()])
def test_a_date_that_cant_be_is_refused(app, add, con, day):
    work = add("Harbor")
    event = re.search(r"/readings/\d+", app.post(f"/books/{work}/status", status="read").json["more"])[0]
    assert app.post(event + "/date", date=day).status_code == 400
    assert reading(con, work).last_read == TODAY


def test_a_book_cant_be_finished_before_it_was_started(app, add, con):
    """It would count as still being read."""
    work = add("Harbor")
    app.post(f"/books/{work}/status", status="reading")
    event = re.search(r"/readings/\d+", app.post(f"/books/{work}/status", status="read").json["more"])[0]
    assert "You started it on" in app.post(event + "/date", date="2001-02-03").json["error"]
    assert reading(con, work).status == "read"


def test_undoing_read_it_goes_back_to_reading(app, add, con):
    work = add("Harbor")
    app.post(f"/books/{work}/status", status="reading")
    undo(app, app.post(f"/books/{work}/status", status="read").json)
    assert reading(con, work).status == "reading"


def test_the_same_button_pressed_twice_counts_once(app, add, con):
    work = add("Harbor")
    for status in ("reading", "read"):
        assert [app.post(f"/books/{work}/status", status=status).status_code for _ in range(2)] == [200, 400]
    assert reading(con, work).times_read == 1


def test_start_reading_shows_on_the_card_with_undo(app, add, con):
    work = add("Harbor")
    app.search()
    done = app.post(f"/books/{work}/status", status="reading", search=1).json
    assert "Reading since today" in done["swap"][f"actions-{work}"]
    undo(app, done)
    assert reading(con, work).status == "unread"


@pytest.mark.parametrize("rating, owned, offered", [
    (5, (1, 2), "<strong>Lantern 2</strong>"),
    (5, (1, 4), "2 books come before this, starting with book 2"),
    (5, (1,), None),
    (3, (1, 2), None),
])
def test_only_a_loved_book_offers_the_next_owned_one(app, add, rating, owned, offered):
    works = [add(f"Lantern {number}", series="Lantern", number=number) for number in owned]
    event = re.search(r"/readings/\d+", app.post(f"/books/{works[0]}/status", status="read").json["more"])[0]
    more = app.post(event + "/rating", rating=rating).json["more"]
    assert offered in more if offered else "Next in the series" not in more


def test_every_action_is_logged_with_its_search(app, add, con):
    work = add("Harbor")
    app.search()
    undo(app, app.post(f"/books/{work}/status", status="reading", search=1).json)
    app.post(f"/books/{work}/status", status="read", search=1)
    logged = con.execute("SELECT kind, search_id, work_id FROM event_log ORDER BY id").fetchall()
    assert [tuple(row) for row in logged] == [("started", 1, work), ("undo", None, work), ("finished", 1, work)]


def test_an_undo_that_isnt_there_or_comes_too_late_changes_nothing(app, add, con):
    work = add("Harbor")
    app.get(app.search())
    first = app.post(f"/books/{work}/status", status="reading").json
    app.post(f"/books/{work}/status", status="read")
    assert "changed again" in undo(app, first).json["error"]
    shown = con.execute("SELECT id FROM event_log WHERE kind = 'shown'").fetchone()[0]
    assert app.post(f"/changes/{shown}/undo").status_code == 400 and app.post("/changes/99/undo").status_code == 404
    assert reading(con, work).status == "read"


def test_unknown_books_and_answers_are_refused(app, add):
    assert app.post("/books/9/status", status="read").status_code == 404
    event = re.search(r"/readings/\d+", app.post(f"/books/{add('Harbor')}/status", status="read").json["more"])[0]
    assert app.post(event + "/rating", rating=4).status_code == 400


def test_life_is_too_short_keeps_a_book_out_of_every_search_until_undone(app, add, con):
    work = add("Harbor")
    path, other = app.search(), app.search("another tale")
    done = app.post(f"/books/{work}/status", status="didnt_finish", search=1).json
    assert app.titles(path) == app.titles(other) == []
    assert app.post(f"/books/{work}/status", status="didnt_finish").status_code == 400
    undo(app, done)
    assert app.titles(path) == app.titles(other) == ["Harbor"]


def test_not_today_only_counts_for_this_search(app, add):
    work = add("Harbor")
    path, other = app.search(), app.search("another tale")
    done = app.post(f"{path}/books/{work}/answer").json
    assert app.titles(path) == [] and app.titles(other) == ["Harbor"]
    undo(app, done)
    assert app.titles(path) == ["Harbor"]


def test_show_in_folder_asks_which_copy_and_knows_paper(app, add, con, monkeypatch):
    shown = []
    monkeypatch.setattr(folders, "show", lambda _con, copy, _settings: shown.append(copy))
    paper = add("Harbor", copies=[{"medium": "physical"}])
    one = add("Quillet", author="Roe, Bo")
    two = add("Zarrow", author="Poe, Cy", copies=[{"version_kind": "cleaned"}, {"medium": "audiobook"}])
    con.execute("UPDATE copy SET path = NULL, libib_id = '1' WHERE work_id = ?", (paper,))
    con.commit()
    assert app.post(f"/books/{paper}/show").json["message"] == "Check your physical library."
    app.post(f"/books/{one}/show")
    more = app.post(f"/books/{two}/show").json["more"]
    copies = {work: [row[0] for row in con.execute("SELECT id FROM copy WHERE work_id = ? ORDER BY id", (work,))] for work in (one, two)}
    assert shown == copies[one] and "Cleaned ebook" in more and "Audiobook" in more
    app.post(re.search(r"/copies/\d+/show", more)[0])
    assert shown[1] in copies[two]


@pytest.fixture
def violent(add, profile):
    """Three books, the violent ones first as they were added first."""
    scores = profile["scores"] | {"violence": {"why": "", "value": 2}}
    return [add("Harbor", profile_changes={"scores": scores}), add("Zarrow", "Roe, Bo", profile_changes={"scores": scores}),
            add("Quillet", "Poe, Cy")]


def test_the_panel_offers_this_books_reasons_and_says_what_is_sent(app, violent):
    panel = app.get(f"{app.search()}/books/{violent[0]}/doubt?outcome=never").text
    assert "Too violent" in panel and "Not this author: Ann Doe" in panel
    assert "goes to OpenAI" in panel and re.search(r'value="never" checked', panel)
    assert "Too violent" not in app.get(f"/searches/1/books/{violent[2]}/doubt").text


def test_a_tapped_reason_moves_books_like_it_down_and_undo_restores_the_picks(app, violent):
    path = app.search()
    done = app.post(f"{path}/books/{violent[0]}/answer", codes=["less:violence"]).json
    page = app.get(path).text
    assert app.titles(path) == ["Quillet", "Zarrow"]
    assert "What you said in this search" in page and "too violent" in page
    undo(app, done)
    assert app.titles(path) == ["Harbor", "Zarrow", "Quillet"] and "What you said" not in app.get(path).text
    assert app.asked == 1  # tapped reasons stay on this PC


def test_typed_words_are_matched_without_the_authors_name(app, violent):
    path = app.search()
    app.meant = "too violent"
    app.post(f"{path}/books/{violent[0]}/answer", words="so much blood")
    assert "so much blood" in app.sent and "Harbor" in app.sent and "Doe" not in app.sent
    assert app.titles(path) == ["Quillet", "Zarrow"]


def test_without_the_ai_typed_words_are_kept_and_tapped_reasons_still_work(app, violent):
    path, app.broken = app.search(), True
    done = app.post(f"{path}/books/{violent[0]}/answer", codes=["less:violence"], words="so much blood").json
    assert "Your words are saved" in done["message"]
    assert app.titles(path) == ["Quillet", "Zarrow"] and "so much blood" in app.get(path).text


@pytest.mark.parametrize("outcome, status", [("not_today", "unread"), ("read", "read"), ("never", "didnt_finish")])
def test_what_happens_to_the_book_is_the_readers_choice_and_can_be_undone(app, violent, con, outcome, status):
    path = app.search()
    done = app.post(f"{path}/books/{violent[0]}/answer", outcome=outcome).json
    assert reading(con, violent[0]).status == status
    assert "Harbor" not in app.titles(path)
    assert ("Harbor" in app.titles(app.search("another tale"))) == (outcome == "not_today")
    undo(app, done)
    assert reading(con, violent[0]).status == "unread" and "Harbor" in app.titles(path)


def test_undo_after_read_it_in_the_panel_also_takes_back_the_date_and_opinion(app, violent, con):
    path = app.search()
    done = app.post(f"{path}/books/{violent[0]}/answer", codes=["less:violence"], outcome="read").json
    assert reading(con, violent[0]).last_read == TODAY
    done = press(app, done["more"], "Not for me").json
    undo(app, press(app, done["more"], "I don't remember").json)
    assert reading(con, violent[0]) == history.Reading()
    assert app.titles(path) == ["Harbor", "Zarrow", "Quillet"]


@pytest.mark.parametrize("data", [{"codes": ["less:humor_level"]}, {"codes": [7]}, {"outcome": "maybe"}, {"words": "x" * 501},
                                  {"remember": "yes"}])
def test_an_answer_the_book_cant_have_is_refused(app, violent, con, data):
    assert app.post(f"{app.search()}/books/{violent[0]}/answer", **data).status_code == 400
    assert con.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0


@pytest.mark.parametrize("status, line, buttons", [
    ("unread", "", ["Start reading", "Add to TBR", "Read it", "Life is too short"]),
    ("tbr", "your TBR list</a>.", ["Start reading", "Take off TBR", "Read it", "Life is too short"]),
    ("reading", "reading this, since", ["Read it", "Life is too short", "Stop reading"]),
    ("read", "read this, finished", ["Read it again", "Mark as not read"]),
    ("loved", "read this, finished", ["Read it again", "Mark as not read"]),
    ("didnt_finish", "It stays out of every search", ["Give it another chance"]),
])
def test_the_book_page_offers_what_fits_the_status(app, add, status, line, buttons):
    work = add("Harbor")
    if status != "unread":
        app.post(f"/books/{work}/status", status=status, here=True)
    page = app.get(f"/books/{work}").text
    assert re.findall(r'id="do-\w+".*?>(.*?)</button>', page, re.DOTALL) == buttons
    assert line in page and f'<option value="{status}" selected>' in page
    assert ("How was it?" in page) == (status in ("read", "loved"))


def test_a_change_on_the_book_page_can_be_undone(app, add, con):
    work = add("Harbor")
    done = press(app, app.get(f"/books/{work}").text, "Read it").json
    assert done["more"] == ""  # the page itself asks how it was
    done = press(app, app.get(f"/books/{work}").text, "Fine").json
    assert reading(con, work).rating == 3
    undo(app, done)
    assert reading(con, work) == history.Reading("read", 1, TODAY)  # only the opinion is gone


def test_a_date_and_an_opinion_can_be_added_to_what_libib_knew(app, add, con):
    work = add("Harbor")
    with con:
        add_row(con, "reading_event", work_id=work, kind="finished", source="libib", rating=4.5, date="2001")
    page = app.get(f"/books/{work}").text
    assert "You gave it 4.5 of 5 stars" in page and "the app knows 2001" in page
    done = press(app, page, "Save date", date="2001-02-03").json
    assert reading(con, work) == history.Reading("read", 1, "2001-02-03", 4.5)
    undo(app, done)
    assert reading(con, work) == history.Reading("read", 1, "2001", 4.5)


def test_another_chance_brings_a_book_back_into_searches(app, violent):
    path = app.search()
    app.post(f"{path}/books/{violent[0]}/answer", outcome="never")
    press(app, app.get(f"/books/{violent[0]}").text, "Give it another chance")
    assert "Harbor" in app.titles(app.search("another tale"))


def test_the_book_page_lists_every_copy_and_shows_only_files_that_are_there(app, add, con):
    work = add("Harbor", copies=[{"version_kind": "cleaned"}, {"medium": "audiobook", "narrator": "Poe Cy"}, {"status": "missing"},
                                 {"medium": "physical"}])
    with con:
        con.execute("UPDATE copy SET path = NULL, libib_id = '1' WHERE medium = 'physical'")
    page = app.get(f"/books/{work}").text
    assert "Cleaned ebook" in page and "read by Poe Cy" in page and "missing at the last scan" in page
    assert "Check your physical library." in page
    assert len(re.findall(r"/copies/\d+/show", page)) == 2


def test_the_book_page_says_what_the_ai_wrote_and_how_sure_it_was(app, add):
    page = " ".join(app.get(f"/books/{add('Harbor', profile_changes={'confidence': 0.2})}").text.split())
    assert "Written by AI on" in page and "It was not sure about this book." in page and "<dt>Pace</dt>" in page
    assert "hasn't described this book yet" in app.get(f"/books/{add('Quillet', profile_changes=None)}").text


def test_a_book_without_a_copy_still_has_its_page(app, add):
    assert "You don't own a copy" in app.get(f"/books/{add('Harbor', copies=())}").text


@pytest.mark.parametrize("came, link", [
    ("/searches/1?pages=2", '<a href="/searches/1?pages=2" data-back>Back to your picks</a>'),
    ("/books/2", '<a href="/books/2" data-back>Back to Quillet</a>'),
    ("/series/1", '<a href="/series/1" data-back>Back to Lantern</a>'),
    ("/authors/1", '<a href="/authors/1" data-back>Back to Ann Doe</a>'),
    ("/lookup?q=doe", '<a href="/lookup?q=doe" data-back>Back to your search</a>'), ("/books/1", None), ("/", None), ("/searches/9", None),
    ("", None),
])
def test_the_way_back_leads_to_the_page_the_reader_came_from(app, add, came, link):
    add("Harbor", series="Lantern", number=1)
    add("Quillet")
    app.search()
    page = app.client.get("/books/1", headers=OWN | {"Referer": f"http://{ADDRESS}{came}"}).text
    assert link in page if link else "data-back" not in page
    assert "data-back" not in app.client.get("/books/1", headers=OWN | {"Referer": f"http://evil.example{came}"}).text


def listed(page):
    """The titles in the tables of a page, in order."""
    return re.findall(r'<td class="title"><a id="book-\d+" href="/books/\d+">(.*?)</a>', page)


@pytest.mark.parametrize("words, leads_to", [("harbor", "/books/1"), ("ann doe", "/authors/1"), ("lantern", "/series/1")])
def test_a_lookup_with_one_match_opens_its_page(app, add, words, leads_to):
    add("Harbor", series="Lantern", number=1)
    page = app.get(f"/lookup?q={words}")
    assert page.status_code == 302 and page.headers["Location"] == leads_to
    assert app.get(leads_to).status_code == 200 and app.asked == 0


def test_a_lookup_shows_authors_series_and_books_that_match(app, add):
    add("Harbor", author="Lantern, Bo")
    add("Quillet", author="Roe, Bo", series="Lantern", number=1, copies=({"medium": "audiobook"}, {}))
    add("Lantern <b>", author="Poe, Cy", copies=())
    page = " ".join(app.get("/lookup?q=lantern").text.split())
    assert "3 matches" in page and "Bo Lantern" in page and "You own 1 book." in page
    assert "Lantern &lt;b&gt;" in page and "Cy Poe. Not in your library. Not read." in page


@pytest.mark.parametrize("words, text", [("zzz", "Nothing found"), ("", "Look something up"), ("%20", "Look something up")])
def test_a_lookup_without_a_match_says_what_to_do(app, add, words, text):
    add("Harbor")
    assert text in app.get(f"/lookup?q={words}").text


def test_a_long_list_of_matches_starts_short_and_can_show_more(app, add):
    works = [add(f"Harbor {number:02}", author=f"Doe {number}, Ann") for number in range(12)]
    page = app.get("/lookup?q=harbor").text
    assert page.count('id="book-') == 10 and "showing 10 of 12" in page
    assert f'href="?q=harbor&amp;pages=2#book-{works[10]}"' in page
    assert app.get("/lookup?q=harbor&pages=2").text.count('id="book-') == 12


def test_the_series_page_lists_books_in_order_with_their_status(app, add):
    two, one = add("Harbor", series="Lantern", number=2), add("Quillet", series="Lantern", number=1)
    add("Zarrow", series="Lantern", copies=())
    app.post(f"/books/{one}/status", status="read")
    page = " ".join(app.get("/series/1").text.split())
    assert listed(page) == ["Quillet", "Harbor", "Zarrow"]
    assert "read 1 of the 2 you own." in page and "<td>Not sure</td>" in page
    assert "Next is book 2, Harbor." in page
    app.post(f"/books/{two}/status", status="reading")
    assert "reading book 2, Harbor." in app.get("/series/1").text


def test_the_reader_chooses_where_a_series_starts_and_can_undo_it(app, add):
    add("Harbor", series="Lantern", number=1)
    two = add("Quillet", series="Lantern", number=2)
    done = press(app, app.get("/series/1").text, "Save", work=str(two)).json
    assert "Start with book 2, Quillet." in app.get("/series/1").text
    assert app.titles(app.search()) == ["Quillet"]
    undo(app, done)
    assert "Start with book 1, Harbor." in app.get("/series/1").text


@pytest.mark.parametrize("work", ["2", "9", "x", ""])
def test_a_series_cant_start_with_a_book_from_elsewhere(app, add, con, work):
    add("Harbor", series="Lantern", number=1)
    add("Quillet")
    assert app.post("/series/1/begin", work=work).status_code == 400
    assert con.execute("SELECT entry_work_id FROM series").fetchone()[0] is None


@pytest.mark.parametrize("owned, step", [((2,), "No next book."), ((1, 4), "Start with book 1"), ((), "No next book.")])
def test_the_series_page_only_suggests_what_can_be_read_now(app, add, owned, step):
    for number in (1, 2, 4):
        add(f"Lantern {number}", series="Lantern", number=number, copies=({},) if number in owned else ())
    assert step in app.get("/series/1").text


def test_an_author_with_many_books_starts_with_some_and_can_show_all(app, add, con):
    works = [add(f"Harbor {number:02}", series="Lantern" if number < 20 else None, number=number) for number in range(35)]
    with con:
        con.execute("UPDATE work_author SET person_id = 1")
    page = app.get("/authors/1").text
    assert len(listed(page)) == 30 and "Showing 30 of 35 books" in page and f"?pages=2#book-{works[30]}" in page
    assert "You own 35 books and have read 0." in page
    assert len(listed(app.get("/authors/1?pages=2").text)) == 35


@pytest.mark.parametrize("path", ["/books/9", "/series/9", "/authors/9"])
def test_a_page_about_nothing_is_missing(app, path):
    assert app.get(path).status_code == 404


def test_lists_show_the_cover_of_a_copy_that_has_one(app, add, con, tmp_path):
    add("Harbor", series="Lantern", number=1, copies=({}, {"medium": "audiobook"}))
    add("Quillet", series="Lantern", number=2)
    second = con.execute("SELECT max(id) FROM copy WHERE work_id = 1").fetchone()[0]
    (tmp_path / f"{second}.jpg").write_bytes(b"x")
    assert re.findall(r'src="(/covers/.*?)"', app.get("/series/1").text) == [f"/covers/{second}", "/covers/0"]


def in_progress(app):
    return re.findall(r'<h3><a id="book-\d+".*?>(.*?)</a>', app.get("/").text)


@pytest.fixture
def three(app, add):
    """Three books in progress, started in this order."""
    works = [add(title) for title in ("Harbor", "Quillet", "Zarrow")]
    for work in works:
        app.post(f"/books/{work}/status", status="reading")
    return works


def test_home_says_how_to_start_when_nothing_is_being_read(app, add):
    add("Harbor")
    page = app.get("/").text
    assert "nothing right now" in page and "Press Start reading" in page and in_progress(app) == []


def test_a_newly_started_book_comes_first_and_the_readers_order_stays(app, add, three):
    assert in_progress(app) == ["Zarrow", "Quillet", "Harbor"]
    assert "is now number 1 of 3" in app.post(f"/reading/{three[0]}/place", place=1).json["message"]
    assert in_progress(app) == ["Harbor", "Zarrow", "Quillet"]
    app.post(f"/books/{add('Plumwick')}/status", status="reading")
    assert in_progress(app) == ["Plumwick", "Harbor", "Zarrow", "Quillet"]


def test_a_finished_book_leaves_the_list_and_undo_puts_it_back_in_its_place(app, three):
    app.post(f"/reading/{three[0]}/place", place=2)
    done = app.post(f"/books/{three[0]}/status", status="read").json
    assert in_progress(app) == ["Zarrow", "Quillet"]
    undo(app, done)
    assert in_progress(app) == ["Zarrow", "Harbor", "Quillet"]


def test_a_book_read_again_comes_first(app, three):
    app.post(f"/reading/{three[2]}/place", place=3)
    for status in ("read", "reading"):
        app.post(f"/books/{three[2]}/status", status=status)
    assert in_progress(app) == ["Zarrow", "Quillet", "Harbor"]


@pytest.mark.parametrize("work, place", [(1, 0), (1, 4), (1, "2"), (1, True), (4, 1), (99, 1)])
def test_a_place_that_isnt_there_is_refused(app, add, three, work, place):
    add("Plumwick")  # book 4, which isn't being read
    assert app.post(f"/reading/{work}/place", place=place).status_code == 400
    assert in_progress(app) == ["Zarrow", "Quillet", "Harbor"]


def test_home_knows_which_books_are_only_on_paper(app, add, con, three):
    with con:
        con.execute("UPDATE copy SET path = NULL, medium = 'physical', libib_id = '1' WHERE work_id = ?", (three[0],))
    page = app.get("/").text
    assert "Check your physical library" in page and page.count("Show in folder") == 2


def on_the_list(app):
    return re.findall(r'<h2><a id="book-\d+".*?>(.*?)</a>', app.get("/tbr").text)


def test_an_empty_tbr_list_says_how_to_add_a_book(app, add):
    add("Harbor")
    page = app.get("/tbr").text
    assert "Your list is empty" in page and "Press Add to TBR" in page and on_the_list(app) == []


def test_add_to_tbr_on_a_card_puts_it_on_top_and_keeps_the_card(app, add):
    for title in ("Harbor", "Quillet"):
        add(title)
    here = app.search()
    app.post("/books/1/status", status="tbr")
    done = app.post("/books/2/status", status="tbr", search=1).json
    assert "on top of your TBR list" in done["message"] and "On your TBR list" in done["swap"]["actions-2"]
    assert on_the_list(app) == ["Quillet", "Harbor"]
    page = app.get(here).text
    assert page.count('<span class="tag on">TBR</span>') == 2 and "Add to TBR" not in page and "on your TBR list" in page
    undo(app, done)
    assert on_the_list(app) == ["Harbor"]


def test_the_tbr_list_can_be_put_in_another_order(app, add):
    for title in ("Harbor", "Quillet", "Zarrow"):
        app.post(f"/books/{add(title)}/status", status="tbr")
    assert "is now number 1 of 3" in app.post("/tbr/2/place", place=1).json["message"]
    assert on_the_list(app) == ["Quillet", "Zarrow", "Harbor"]
    assert app.post("/tbr/1/place", place=4).status_code == 400


def test_take_off_the_list_has_undo(app, add):
    app.post(f"/books/{add('Harbor')}/status", status="tbr")
    done = press(app, app.get("/tbr").text, "Take off the list").json
    assert "is off your TBR list" in done["message"] and on_the_list(app) == []
    undo(app, done)
    assert on_the_list(app) == ["Harbor"]


def test_a_listed_book_that_left_the_library_stays_and_says_so(app, add, con):
    app.post(f"/books/{add('Harbor')}/status", status="tbr")
    with con:
        con.execute("UPDATE copy SET status = 'missing'")
    page = app.get("/tbr").text
    assert "Not in your library" in page and "Take off the list" in page and ">Start reading<" not in page


@pytest.mark.parametrize("status, offered", [("unread", True), ("didnt_finish", True), ("read", False), ("loved", False)])
def test_the_dropdown_offers_tbr_only_for_a_book_that_can_be_listed(app, add, status, offered):
    work = add("Harbor", series="Lantern", number=1)
    if status != "unread":
        app.post(f"/books/{work}/status", status=status)
    assert ('<option value="tbr"' in app.get("/series/1").text) == offered


def test_a_series_where_only_a_book_was_turned_down_isnt_started(app, add):
    works = [add(title, series="Lantern", number=number) for number, title in enumerate(("Harbor", "Quillet", "Zarrow"), 1)]
    app.post(f"/books/{works[0]}/status", status="didnt_finish")
    app.post(f"/books/{works[2]}/status", status="tbr")
    page = app.get("/series/1").text
    assert "You haven&#39;t started this series" in page or "You haven't started this series" in page
    assert "Start with book 2, Quillet." in page and "Start with another book" in page


def test_a_card_says_that_the_tbr_list_helped_also_when_other_reasons_count_more(app, add):
    add("Harbor", profile_changes={"genre_primary": "mystery", "tone": ["dark", "whimsical", "hopeful"], "ending": "happy"})
    app.post("/books/1/status", status="tbr")
    page = app.get(app.search(genres=["mystery"], tones=["dark", "whimsical", "hopeful"], endings=["happy"])).text
    why = re.search(r"<strong>Why this one:</strong> (.*?)</p>", page, re.DOTALL)[1]
    assert "on your TBR list" in why and "mystery" in why


def test_home_has_todays_picks_with_their_own_buttons(app, add):
    for title in ("Harbor", "Quillet"):
        add(title, profile_changes={"genre_primary": "cozy fantasy"})
    page = app.get("/").text
    [first] = app.titles("/")
    assert "three picks" in page and page.count("You have no unread book of this kind") == 2 and app.asked == 0
    done = press(app, page, "Show another").json
    [second] = app.titles("/")
    assert second != first
    undo(app, done)
    assert app.titles("/") == [first]


def test_a_pick_of_today_that_was_started_moves_to_the_books_in_progress(app, add):
    add("Harbor", profile_changes={"genre_primary": "cozy fantasy"})
    add("Quillet", profile_changes={"genre_primary": "cozy fantasy"})
    [first] = app.titles("/")
    press(app, app.get("/").text.split("three picks")[1], "Start reading")
    assert in_progress(app) == [first] and app.titles("/") != [first]


def test_three_others_changes_every_pick(app, add):
    for title, genre in (("Harbor", "crime"), ("Quillet", "crime"), ("Zarrow", "space opera"), ("Plumwick", "space opera")):
        add(title, profile_changes={"genre_primary": genre})
    before = app.titles("/")
    press(app, app.get("/").text, "Show three others")
    assert len(before) == 2 and not set(before) & set(app.titles("/"))


def wished(app):
    return re.findall(r"<h2>(.*?)</h2>", app.get("/wish-list").text)[:-1]  # the last one is "Add a book"


def test_an_empty_wish_list_says_so_and_offers_no_csv(app):
    page = app.get("/wish-list").text
    assert "Your wish list is empty" in page and "Save as CSV" not in page


def test_a_wish_is_shown_escaped_and_is_never_a_pick(app, add):
    add("Harbor")
    done = app.post("/wish-list", title="<b>Quillet</b>", author="Bo Roe", already_read=True).json
    page = app.get("/wish-list").text
    assert wished(app) == ["&lt;b&gt;Quillet&lt;/b&gt;"] and "read it. Added" in page
    assert app.titles(app.search()) == ["Harbor"]
    undo(app, done)
    assert wished(app) == []


def test_the_wish_list_can_be_ordered_and_undone(app):
    for title in ("Harbor", "Quillet", "Zarrow"):
        app.post("/wish-list", title=title, author="")
    app.post("/wish-list/1/place", place=1)
    assert wished(app) == ["Harbor", "Zarrow", "Quillet"]
    done = app.post("/wish-list/3/off").json
    assert wished(app) == ["Harbor", "Quillet"]
    undo(app, done)
    assert wished(app) == ["Harbor", "Zarrow", "Quillet"]
    assert app.post("/wish-list/1/place", place=4).status_code == app.post("/wish-list/9/off").status_code == 400


def test_home_and_the_wish_list_say_that_a_wished_book_arrived(app, add):
    app.post("/wish-list", title="Harbor", author="Ann Doe")
    assert "in your library now" not in app.get("/").text
    add("Harbor")
    assert "to be in your library now" in app.get("/").text
    page = app.get("/wish-list").text
    assert 'href="/books/1"' in page and "is in your library now" in page and wished(app) == ["Harbor"]


def test_save_as_csv_writes_the_file_and_says_where(app, tmp_path):
    app.post("/wish-list", title="Harbor", author="")
    assert "Saved one book as wish_list.csv, in the app's data folder." in app.post("/wish-list/csv").json["message"]
    assert (tmp_path / "data" / "wish_list.csv").exists()


@pytest.fixture
def gappy(add):
    """Books 2 and 5 of a series are owned, so 1, 3 and 4 are missing."""
    add("Harbor", series="Lantern", number=2)
    add("Quillet", series="Lantern", number=5)


def test_a_missing_book_goes_on_the_wish_list_from_the_list_and_off_again(app, gappy):
    done = press(app, app.get("/missing").text, "Add to wish list").json
    assert done["message"] == "Book 1 of Lantern is on your wish list." and wished(app) == ["Book 1 of Lantern"]
    page = app.get("/missing").text
    assert page.count(">Add to wish list<") == 2 and "Add all 2" in page
    press(app, page, "Take off")
    assert wished(app) == []


def test_add_all_adds_the_rest_in_order_and_undo_takes_them_off(app, gappy):
    app.post("/series/1/wish", numbers=[3])
    done = press(app, app.get("/missing").text, "Add all 2").json
    assert wished(app) == ["Book 1 of Lantern", "Book 4 of Lantern", "Book 3 of Lantern"]
    undo(app, done)
    assert wished(app) == ["Book 3 of Lantern"]


@pytest.mark.parametrize("numbers", [[], [2], [6], ["1"], [True], [1, 9]])
def test_only_a_missing_book_can_be_added_from_a_series(app, gappy, numbers):
    assert app.post("/series/1/wish", numbers=numbers).status_code == 400 and wished(app) == []


def test_the_title_of_a_missing_book_can_be_typed_and_undone(app, gappy):
    app.post("/series/1/wish", numbers=[3])
    done = press(app, app.get("/wish-list").text, "Save title", title="The Tin Orchard").json
    page = app.get("/wish-list").text
    assert wished(app) == ["The Tin Orchard"] and "book 3 of Lantern" in page and "Save title" not in page
    undo(app, done)
    assert wished(app) == ["Book 3 of Lantern"]


def test_missing_books_can_be_only_those_of_series_that_were_started(app, add, gappy):
    book = add("Zarrow", series="Plumwick", number=2)
    app.post(f"/books/{book}/status", status="reading")
    assert "2 series" in app.get("/missing").text
    page = app.get("/missing?show=started").text
    assert "Plumwick" in page and "Lantern" not in page


def test_a_long_list_of_series_starts_short(app, add):
    for number in range(21):
        add(f"Harbor {number}", series=f"Lantern {number:02}", number=2)
    page = app.get("/missing").text
    assert page.count("<section") == 20 and "21 missing books in 21 series" in page and "pages=2#series-21" in page
    assert app.get("/missing?pages=2").text.count("<section") == 21


def test_the_series_page_has_the_missing_books_in_their_places(app, gappy):
    page = app.get("/series/1").text
    table = page.split("<tbody>")[1]
    assert re.findall(r"<td>(\d)</td>", table) == ["1", "2", "3", "4", "5"] and table.count(">Add to wish list<") == 3
    assert "<span>3 to 4</span>" in page
    assert press(app, table, "Add to wish list").status_code == 200 and wished(app) == ["Book 1 of Lantern"]


@pytest.fixture
def editable(add, con):
    """A book with a copy that has a name of its own, as a scan leaves it."""
    def editable(title="Harbor", author="Doe, Ann", **values):
        book = add(title, author, **values)
        with con:
            con.execute("UPDATE copy SET title = ?1, title_source = 'filename', author = ?2, author_source = 'filename',"
                        " series = ?3, series_source = ?4,"
                        " series_number = ?5 WHERE work_id = ?6",
                        (title, author, values.get("series"), "filename" if values.get("series") else None, values.get("number"), book))
            con.execute("UPDATE work SET series_source = 'filename', series_number_source = 'filename' WHERE id = ?"
                        " AND series_id IS NOT NULL", (book,))
        return book
    return editable


def form_of(page):
    """What the form on the edit page would send."""
    values = {name: html.unescape(value) for name, value in re.findall(r'<input class="field[^>]* name="(\w+)" value="([^"]*)"', page)}
    lists = {name: (re.findall(r'value="(\d+)" selected', options) or ["0"])[0] for name, options in
             re.findall(r'<select class="field" id="edit-\w+" name="(\w+)"[^>]*>(.*?)</select>', page, re.DOTALL)}
    return values | lists | {"description": html.unescape(re.search(r"<textarea[^>]*>\n(.*?)</textarea>", page, re.DOTALL)[1]), "same": ""}


def test_the_edit_page_shows_where_each_detail_comes_from(app, editable):
    book = editable(series="Lantern", number=1)
    assert f'href="/books/{book}/edit"' in app.get(f"/books/{book}").text and f'href="/books/{book}/edit"' in app.get(app.search()).text
    page = app.get(f"/books/{book}/edit").text
    assert page.count(">From the file name.</span>") == 4 and page.count(">From the AI.</span>") == 5
    assert form_of(page)["authors"] == "Ann Doe" and form_of(page)["number"] == "1"


def test_saved_details_and_scores_show_on_every_page_until_undone(app, editable):
    book = editable()
    sent = form_of(app.get(f"/books/{book}/edit").text) | {"title": "<i>Quiet</i> Lake", "description": "One.\nTwo.", "violence": "3"}
    done = app.post(f"/books/{book}/edit", **sent).json
    assert done["go"] == f"/books/{book}/files"
    assert "<i>Quiet" not in app.get(done["go"]).text
    for path in (f"/books/{book}", app.search()):
        page = app.get(path).text
        assert "&lt;i&gt;Quiet&lt;/i&gt; Lake" in page and "<i>Quiet" not in page
        assert "<strong>3 of 3</strong>" in page and "One.\nTwo." in page
    assert app.get(f"/books/{book}/edit").text.count(">From you.</span>") == 3
    undo(app, done)
    page = app.get(f"/books/{book}").text
    assert "Quiet" not in page and "3 of 3" not in page


def test_an_untouched_form_changes_nothing(app, editable):
    book = editable(series="Lantern", number=2.5)
    assert "nothing was changed" in app.post(f"/books/{book}/edit", **form_of(app.get(f"/books/{book}/edit").text)).json["message"]


def test_a_blank_title_is_refused(app, editable):
    book = editable()
    answer = app.post(f"/books/{book}/edit", **form_of(app.get(f"/books/{book}/edit").text) | {"title": " "})
    assert answer.status_code == 400 and "needs a title" in answer.json["error"]


@pytest.mark.parametrize("answer, books", [("yes", 1), ("no", 2)])
def test_a_title_that_another_book_has_is_asked_about(app, con, editable, answer, books):
    book, _other = editable(), editable("Quiet Lake")
    sent = form_of(app.get(f"/books/{book}/edit").text) | {"title": "Quiet Lake"}
    asked = app.post(f"/books/{book}/edit", **sent).json["ask"]
    assert "Is this the same book?" in asked and "by Ann Doe" in asked
    app.post(f"/books/{book}/edit", **sent | {"same": answer})
    assert con.execute("SELECT count(*) FROM work WHERE title = 'Quiet Lake'").fetchone()[0] == books


def test_the_rating_follows_the_scores_without_saving(app, editable, con):
    book = editable()
    levels = dict.fromkeys(("violence", "profanity", "romance", "humor_level"), "0") | {"sexual_content": "3"}
    assert app.post(f"/books/{book}/rating", **levels).json == {"rating": "NC-17", "because": "Because of sexual content 3 of 3."}
    assert con.execute("SELECT count(*) FROM correction").fetchone()[0] == 0


def test_your_changes_lists_every_detail_with_undo(app, editable):
    assert "You haven't corrected any details" in app.get("/changes").text
    book = editable()
    app.post(f"/books/{book}/edit", **form_of(app.get(f"/books/{book}/edit").text) | {"title": "Quiet Lake", "humor_level": "2"})
    page = app.get("/changes").text
    assert "2 changed details" in page and "<strong>2 of 3</strong>" in page
    done = press(app, page, "Undo").json
    assert "1 changed detail." in app.get("/changes").text
    undo(app, done)
    assert "2 changed details" in app.get("/changes").text


def test_a_chosen_start_of_a_series_is_in_your_changes(app, editable):
    editable(series="Lantern", number=1)
    second = editable("Quillet", series="Lantern", number=2)
    app.post(f"/books/{second}/edit", **form_of(app.get(f"/books/{second}/edit").text) | {"start": str(second)})
    page = app.get("/changes").text
    assert "starts with <strong>Quillet</strong>" in page
    press(app, page, "Undo")
    assert "starts with" not in app.get("/changes").text


def test_the_ai_describes_a_book_again_only_when_asked(app, con, editable, profile):
    book = editable()
    con.execute("UPDATE profile SET created_at = '2001-02-03T00:00:00Z'")
    con.commit()
    app.post(f"/books/{book}/edit", **form_of(app.get(f"/books/{book}/edit").text) | {"description": "A lamp."})
    assert app.asked == 0 and "Describe it again" in app.get(f"/books/{book}").text
    app.described = profile | {"hook": "Someone counts one lamp."}
    assert "again" in app.post(f"/books/{book}/describe").json["message"]
    page = app.get(f"/books/{book}").text
    assert app.asked == 1 and "Someone counts one lamp." in page and "Describe it again" not in page


def test_the_next_book_after_a_loved_one_can_go_on_the_tbr_list(app, add):
    first = add("Harbor", series="Lantern", number=1)
    second = add("Quillet", series="Lantern", number=2)
    offer = app.post(f"/books/{first}/status", status="loved").json["more"]
    press(app, offer, "Add to TBR")
    assert f'href="/books/{second}"' in app.get("/tbr").text


def test_changes_say_what_can_go_to_libib_and_save_it(app, con, editable, tmp_path):
    book = editable()
    app.post(f"/books/{book}/edit", **form_of(app.get(f"/books/{book}/edit").text) | {"title": "Quiet Lake", "violence": "3"})
    assert "Can't: it isn&#39;t in Libib" in app.get("/changes").text and "0 of 1 book" in app.get("/changes").text
    with con:
        add_row(con, "libib_row", libib_id="1", work_id=book, data=json.dumps({"title": "Harbor", "ean_isbn13": "9780000000002"}))
    page = app.get("/changes").text
    assert "Can go to Libib" in page and "Stays in the app" in page and "Save a CSV with one book" in page
    assert "Save a CSV with all" not in page
    assert "Saved “Quiet Lake” as" in app.post("/changes/libib-csv", first=True).json["message"]
    assert "Quiet Lake" in (tmp_path / "libib_changes.csv").read_text(encoding="utf-8-sig")


# ---- Messages when something is missing or goes wrong (UI-8)

@pytest.mark.parametrize("books, wished, copies, text, button", [
    (1, {"highest_rating": "PG"}, {"medium": "ebook"}, "One book fits if you allow PG-13.", "Allow PG-13"),
    (2, {"highest_rating": "PG"}, {"medium": "ebook"}, "2 books fit if you allow PG-13.", "Allow PG-13"),
    (1, {"format": "audio"}, {"medium": "ebook"}, "One book fits in another format.", "Any format"),
    (1, {"version": "cleaned"}, {"medium": "ebook"}, "One book fits if any copy will do.", "Any copy"),
    (1, {"short_stories": True}, {"medium": "ebook"}, "One book fits without “Short stories”.", "Take off “Short stories”"),
    (1, {"audiences": ["young adult"]}, {"medium": "ebook"}, "One book fits without “For young adult readers”.",
     "Take off “For young adult readers”"),
])
def test_when_nothing_fits_the_page_names_the_one_limit_to_let_go(app, add, profile, books, wished, copies, text, button):
    violent = profile["scores"] | {"violence": {"why": "Made up.", "value": 2}}
    for number in range(books):
        add(f"Harbor {number}", author=f"Doe {number}, Ann", copies=(copies,), profile_changes={"scores": violent})
    url = app.search(**wished)
    page = app.get(url).text
    assert "Nothing you own fits all of that" in page and text in page and f">{button}<" in page
    press(app, page, button)
    assert len(app.titles(url)) == books


def test_when_two_limits_are_in_the_way_no_single_one_is_named(app, add):
    add("Harbor")
    page = app.get(app.search(format="audio", short_stories=True)).text
    assert "Nothing you own fits all of that" in page and "Try other words" in page and 'id="looser"' not in page


def test_the_first_start_says_what_to_do_first(app, add):
    page = app.get("/").text
    assert "No books yet" in page and "run.bat scan" in page and "What are you in the mood for?" not in page
    add("Harbor", profile_changes=None)
    add("Quillet", profile_changes=None)
    page = app.get("/").text
    assert "found 2 books" in page and "costs about $0.00 and takes about a minute" in page and "run.bat profiles --send" in page
    assert "have no ratings yet" in app.get(app.search()).text
    add("Zarrow")
    assert "What are you in the mood for?" in app.get("/").text


def test_an_unknown_model_has_no_price_on_the_first_start(trial, add):
    add("Harbor", profile_changes=None)
    page = trial(model="plumwick-1").get("/").text
    assert "found one book" in page and "costs about" not in page


def test_a_change_while_another_program_holds_the_database_says_so(app, con, add, monkeypatch):
    book = add("Harbor")
    connect = db.connect

    def impatient(path):
        connection = connect(path)
        connection.execute("PRAGMA busy_timeout = 0")
        return connection
    monkeypatch.setattr(db, "connect", impatient)
    con.execute("BEGIN IMMEDIATE")
    answer = app.post(f"/books/{book}/status", status="tbr")
    con.rollback()
    assert answer.status_code == 503 and "That wasn't saved, because another program" in answer.json["error"]


def test_a_title_that_is_not_found_can_go_on_the_wish_list(app, add):
    add("Harbor")
    page = app.get("/lookup?q=plumwick+%26+%22quillet%22").text
    link = html.unescape(re.search(r'href="(/wish-list\?title=[^"#]*)', page)[1])
    assert 'value="plumwick &amp; &#34;quillet&#34;"' in app.get(link).text


# ---- Marking many books as read (TRK-2)

def ticks(page):
    return re.findall(r'name="books" value="(\d+)" checked', page)


@pytest.fixture
def universe(add, con):
    """A series with a sub-series, and books in every state."""
    books = {title: add(title, series="Lantern", number=number) for title, number in
             (("Harbor", 1), ("Quillet", 2), ("Zarrow", 3), ("Ottermere", 4), ("Plumwick", None))}
    books["Fennimore"] = add("Fennimore", series="Lantern Nights", number=1)
    books["Tarnwickle"] = add("Tarnwickle", series="Lantern", number=6, copies=())
    books["Brindlecote"] = add("Brindlecote")
    for title, choice in (("Quillet", "read"), ("Zarrow", "didnt_finish"), ("Ottermere", "reading")):
        history.change(con, books[title], choice, date.today())
    with con:
        con.execute("UPDATE series SET parent_id = (SELECT id FROM series WHERE name = 'Lantern') WHERE name = 'Lantern Nights'")
    return books


def number_of(con, name):
    return con.execute("SELECT id FROM series WHERE name = ?", (name,)).fetchone()[0]


def test_the_panel_lists_only_owned_books_without_history(app, con, universe):
    page = app.get(f"/mark-read?series={number_of(con, 'Lantern')}").text
    assert ticks(page) == [str(universe[title]) for title in ("Harbor", "Plumwick", "Fennimore")]
    assert "Mark 3 books as read" in page and "Lantern Nights" in page
    assert '<a class="button" href="/">Home</a>' in page  # like every panel
    assert "Left as they are: 1 read already, 1 marked “Life is too short”, 1 in progress." in page
    assert ticks(app.get(f"/mark-read?series={number_of(con, 'Lantern Nights')}").text) == [str(universe["Fennimore"])]
    person = con.execute("SELECT id FROM person").fetchone()[0]
    page = app.get(f"/mark-read?author={person}").text
    assert len(ticks(page)) == 4 and "Not in a series" in page


def test_series_and_author_pages_open_the_panel(app, con, universe):
    series, person = number_of(con, "Lantern"), con.execute("SELECT id FROM person").fetchone()[0]
    assert f'data-open="/mark-read?series={series}"' in app.get(f"/series/{series}").text
    page = app.get(f"/authors/{person}").text
    assert f'data-open="/mark-read?author={person}"' in page and f'data-open="/mark-read?series={series}"' in page


@pytest.mark.parametrize("address", ["/mark-read", "/mark-read?series=99", "/mark-read?author=x", "/mark-read?before=99"])
def test_a_panel_for_nothing_is_a_missing_page(app, address):
    assert app.get(address).status_code == 404


@pytest.mark.parametrize("typed, kept", [("", None), ("2001-02-03", "2001-02-03")])
def test_the_ticked_books_are_read_and_an_unknown_date_stays_unknown(app, con, add, typed, kept):
    one, other, third = add("Harbor"), add("Quillet"), add("Zarrow")
    done = app.post("/mark-read", books=[str(one), str(other)], date=typed).json
    assert done["message"] == "Marked 2 books as read."
    assert (reading(con, one).status, reading(con, one).last_read, reading(con, one).rating) == ("read", kept, None)
    assert reading(con, other).status == "read" and reading(con, third).status == "unread"


def test_one_undo_takes_back_all_of_them_and_their_places_on_the_tbr_list(app, con, add):
    books = [add(title) for title in ("Harbor", "Quillet", "Zarrow", "Ottermere")]
    for book in books:
        history.change(con, book, "tbr", date.today())
    before = history.tbr(con)
    done = app.post("/mark-read", books=[str(books[0]), str(books[2]), str(books[3])], date="").json
    assert history.tbr(con) == [books[1]]
    assert undo(app, done).json["message"] == "Undone."
    assert history.tbr(con) == before and not history.readings(con)
    assert undo(app, done).status_code == 400


def test_undo_leaves_a_book_alone_that_was_changed_since_and_names_it(app, con, add):
    one, other = add("Harbor"), add("Quillet")
    done = app.post("/mark-read", books=[str(one), str(other)], date="").json
    history.rate(con, history.last_finish(con, other)["id"], 5)
    assert undo(app, done).json["message"] == "Undone, except for “Quillet”: changed again since."
    assert reading(con, one).status == "unread" and reading(con, other).rating == 5


def test_either_all_books_are_marked_or_none(app, con, add):
    one, gone = add("Harbor"), add("Quillet", copies=())
    for sent in ({"books": [str(one), str(gone)]}, {"books": [str(one), "999"]}, {"books": [str(one)], "date": "2998-01-01"},
                 {"books": [str(one)], "date": "soon"}, {"books": []}, {"books": ["x"]}, {"books": [one]}):
        assert app.post("/mark-read", **{"date": ""} | sent).status_code == 400
    assert not history.readings(con)


def test_a_book_that_got_history_since_the_panel_opened_is_left_as_it_is(app, con, add):
    one, other = add("Harbor"), add("Quillet")
    history.change(con, other, "reading", date.today())
    assert app.post("/mark-read", books=[str(one), str(other)], date="").json["message"] == "Marked one book as read."
    assert reading(con, other).status == "reading"
    assert app.post("/mark-read", books=[str(one), str(other)], date="").status_code == 400


def test_marking_many_is_refused_from_another_site(app, con, add):
    book = add("Harbor")
    for headers in (OWN | {"Origin": "http://evil.example"}, OWN | {"X-Launch-Token": "wrong"}):
        assert app.client.post("/mark-read", headers=headers, json={"books": [str(book)], "date": ""}).status_code == 403
    assert not history.readings(con)


@pytest.mark.parametrize("status", ["reading", "read", "loved"])
def test_after_a_later_book_the_app_offers_the_earlier_ones(app, add, status):
    books = {number: add(f"Harbor {number}", series="Lantern", number=number) for number in (0.5, 1, 2, 3, 4, None)}
    add("Quillet", series="Lantern", number=2.5, copies=())
    done = app.post(f"/books/{books[3]}/status", status=status).json
    assert "Did you read #0.5, #1 and #2 too?" in done["more"]
    [address] = re.findall(r'data-open="(.+?)"', done["more"])
    assert ticks(app.get(address).text) == [str(books[number]) for number in (0.5, 1, 2)]


def test_nothing_is_offered_without_earlier_books_or_a_known_number(app, add):
    first, unknown = add("Harbor", series="Lantern", number=1), add("Quillet", series="Lantern")
    for book in (first, unknown, add("Zarrow")):
        assert "too?" not in app.post(f"/books/{book}/status", status="read").json["more"]


# ---- What the app has learned (SET-5)

@pytest.fixture
def taught(app, add, con):
    """Two books that were too violent, and two that were loved."""
    violent = {"scores": {scale: {"why": "", "value": 2 if scale == "violence" else 0} for scale in profiles.SCALES}}
    for number in range(8):
        add(f"Plumwick {number}", "Roe, Bo")
    said = [add(title, "Roe, Ben", profile_changes=violent) for title in ("Harbor", "Quillet")]
    for book in said:
        app.post(f"{app.search(f'tale {book}')}/books/{book}/answer", codes=["less:violence"])
    for title in ("Zarrow", "Ottermere"):
        book = add(title, "Poe, Cy")
        history.change(con, book, "loved", date.today())
    return said


def sent_by(page, label):
    """What the buttons with this label would send."""
    return [json.loads(sent) for sent, text in re.findall(r"<button[^>]*data-send='([^']+)'>([^<]+)</button>", page) if text == label]


def test_the_page_shows_what_was_learned_from_which_books_and_where_to_change_it(app, taught):
    page = app.get("/learned").text
    assert "<strong>Too violent</strong> (medium)" in page and "<strong>You liked books with Cy Poe as the author</strong> (mild)" in page
    for book in taught:
        assert f'href="/books/{book}"' in page
    assert f", {TODAY}" in page and "5 stars" in page and "config.local.toml" in page
    assert len(sent_by(page, "Forget")) == 2 and len(sent_by(page, "Forget all")) == 1  # none for the ratings


def test_an_empty_page_says_how_the_app_learns(app):
    assert "Nothing yet. The app learns when" in app.get("/learned").text


def test_one_book_or_a_whole_line_can_be_forgotten_and_undone(app, taught):
    page = app.get("/learned").text
    app.post("/learned/forget", **sent_by(page, "Forget")[0])
    assert "<strong>Too violent</strong> (mild)" in app.get("/learned").text
    done = app.post("/learned/forget", **sent_by(page, "Forget all")[0]).json
    assert "Too violent" not in app.get("/learned").text
    assert undo(app, done).json["message"] == "Undone."
    assert "<strong>Too violent</strong> (mild)" in app.get("/learned").text  # the first one stays forgotten


@pytest.mark.parametrize("reasons", [["1"], [True], [0], [-1], [10**30], "1", [999], []])
def test_forgetting_something_else_is_refused(app, con, taught, reasons):
    assert app.post("/learned/forget", reasons=reasons).status_code == 400
    assert con.execute("SELECT count(*) FROM feedback_reason WHERE removed_at IS NOT NULL").fetchone()[0] == 0


@pytest.mark.parametrize("address", ["/learned/forget", "/learned/remember"])
def test_forgetting_is_refused_from_another_site(app, con, taught, address):
    for headers in (OWN | {"Origin": "http://evil.example"}, OWN | {"X-Launch-Token": "wrong"}):
        assert app.client.post(address, headers=headers, json={"reasons": [1]}).status_code == 403
    assert app.get(address).status_code == 405
    assert con.execute("SELECT count(*) FROM feedback_reason WHERE removed_at IS NOT NULL").fetchone()[0] == 0


def test_the_page_can_be_reached_from_your_changes_and_the_panel(app, add):
    book = add("Harbor")
    assert 'href="/learned"' in app.get("/changes").text
    assert 'href="/learned"' in app.get(f"{app.search()}/books/{book}/doubt").text


# ---- Numbers that no row can have

@pytest.mark.parametrize("wrong", [10**30, 2**63, 2**63 - 1])
def test_a_number_that_no_row_has_is_refused_at_every_address(app, con, add, wrong):
    """Also one that is too large for the database."""
    book = add("Harbor", series="Lantern", number=1)
    history.change(con, book, "read", date.today())
    right = {"number": int(app.search().rsplit("/", 1)[1]), "work": book, "copy": 1, "event": 1, "field": "title"}
    tried = 0
    for rule in app.client.application.url_map.iter_rules():
        for name in rule.arguments & {"number", "work", "event", "copy"} if rule.endpoint != "cover" else ():
            address = rule.build(right | {name: wrong}, append_unknown=False)[1]
            reply = app.get(address) if "GET" in rule.methods else app.post(address, rating=5)
            assert reply.status_code == 404 or (reply.status_code == 400 and "list has changed" in reply.json["error"]), address
            tried += 1
    assert tried > 30


@pytest.mark.parametrize("address", ["/changes?pages=", "/changes?names=", "/lookup?q=quillet&pages=", "/missing?pages=",
                                     "/authors/1?pages=",
                                     "/series/1?pages=", "/searches/1?pages=", "/covers/"])
def test_asking_for_very_many_pages_shows_all_there_is(app, add, address):
    add("Harbor", series="Lantern", number=1)
    app.search()
    assert app.get(f"{address}{10**30}").status_code == 200
