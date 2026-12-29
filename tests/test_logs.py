import logging

import pytest

from epub_recommender import cli, logs


@pytest.fixture
def log(log_file):
    logs.start()
    return logging.getLogger("epub_recommender.test")


@pytest.mark.parametrize("key", ["sk-proj-synthetic_0123", "AIzaSynthetic-0123456"])
def test_text_shaped_like_an_api_key_is_never_logged(log, log_file, key):
    log.info("Calling with %s", key)
    assert key not in log_file.read_text(encoding="utf-8")


def test_the_saved_key_is_hidden_whatever_it_looks_like(log, log_file):
    logs.hide("oddly shaped key")
    log.info("Calling with oddly shaped key now")
    assert "Calling with [hidden] now" in log_file.read_text(encoding="utf-8")


def test_keys_in_tracebacks_are_hidden(log, log_file):
    try:
        raise RuntimeError("Authorization: Bearer synthetic.token")
    except RuntimeError:
        log.exception("Failed")
    text = log_file.read_text(encoding="utf-8")
    assert "RuntimeError" in text and "synthetic.token" not in text


def test_ai_libraries_cannot_log_the_prompts_they_send(log, log_file):
    logging.getLogger("openai._base_client").debug("Request options: my private prompt")
    logging.getLogger("httpx").info("POST my private prompt")
    log.info("Done")
    assert "private prompt" not in log_file.read_text(encoding="utf-8")


def test_starting_twice_does_not_write_lines_twice(log, log_file):
    logs.start()
    log.info("Once")
    assert log_file.read_text(encoding="utf-8").count("Once") == 1


def test_unexpected_error_is_logged_and_shown_without_a_traceback(monkeypatch, capsys, log_file):
    def broken(prompt):
        raise RuntimeError("synthetic bug")
    monkeypatch.setattr(cli, "getpass", broken)
    assert cli.main(["set-key", "openai"]) == 1
    shown = capsys.readouterr().err
    assert str(log_file) in shown and "Traceback" not in shown and "synthetic bug" not in shown
    assert "RuntimeError: synthetic bug" in log_file.read_text(encoding="utf-8")
