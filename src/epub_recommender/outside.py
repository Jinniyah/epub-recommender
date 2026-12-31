"""Asks an outside service about one book after the other, politely (ADR-011)."""
from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import TypeVar
from urllib.error import HTTPError

from .errors import AppError

log = logging.getLogger(__name__)

FAILURES_IN_A_ROW = 3
REFUSED = (403, 429)  # not allowed, or too many questions

Question = TypeVar("Question")
Reply = TypeVar("Reply")
Progress = Callable[[str, int, int], None]


def ask_each(service: str, questions: Sequence[Question], ask: Callable[[Question], Reply],
             save: Callable[[Question, Reply], None], progress: Progress) -> None:
    """Each answer is saved at once, so stopping loses nothing. Stops when the service refuses or doesn't answer."""
    failures = 0
    for done, question in enumerate(questions, start=1):
        try:
            reply = ask(question)
        except (OSError, ValueError, LookupError, TypeError) as error:  # no connection, or not the expected answer
            log.warning("%s gave no usable answer: %s", service, type(error).__name__)
            failures += 1
            if failures == FAILURES_IN_A_ROW or (isinstance(error, HTTPError) and error.code in REFUSED):
                raise AppError(f"{service} isn't answering. Everything found so far is saved: try again later.") from None
            continue
        failures = 0
        save(question, reply)
        progress(service, done, len(questions))
