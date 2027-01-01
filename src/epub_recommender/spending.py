"""What the AI costs, and the monthly limit that no call may pass (ADR-006)."""
from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from .common.llm import MOST_CALLS, Answer, LLMError, Usage
from .config import Llm
from .errors import AppError

Ask = Callable[[str], Answer]  # sends one question to the AI

_lock = threading.Lock()
_set_aside: list[float] = []  # the most that each question now on its way can cost, in the whole app

MOST_OUT = 2_000  # tokens in one answer; a profile takes about 500


@dataclass(frozen=True)
class Model:
    """Dollars for a million tokens, and the options the model needs."""
    price_in: float
    price_out: float
    options: Mapping[str, Any]

    def cost(self, usage: Usage) -> float:
        return (usage.tokens_in * self.price_in + usage.tokens_out * self.price_out) / 1_000_000

    def most(self, *sent: str) -> Usage:
        """More than one question can ever use, all its tries included. A token is at least one byte."""
        return Usage(MOST_CALLS * sum(len(text.encode()) for text in sent), MOST_CALLS * MOST_OUT)


# From developers.openai.com/api/docs/pricing on 2026-12-30. price_in is the rate for text that OpenAI stores to reuse,
# the highest one, because the answer doesn't say which rate applied: the real bill is lower. No thinking: it's billed too.
MODELS = {"gpt-6-luna": Model(0.125, 0.50, {"reasoning_effort": "none", "max_completion_tokens": MOST_OUT})}


def model_for(settings: Llm) -> Model:
    if settings.provider != "openai" or settings.model not in MODELS:
        raise AppError(f"The app doesn't know what {settings.model} costs, so it can't keep to your spending limit. "
                       f"In [llm] in config.local.toml, set provider to \"openai\" and model to: {', '.join(MODELS)}.")
    return MODELS[settings.model]


def this_month(con: sqlite3.Connection) -> float:
    """Dollars logged since the first of the month (UTC), whatever they were for."""
    return con.execute("SELECT coalesce(sum(cost_usd), 0) FROM cost_log"
                       " WHERE created_at >= strftime('%Y-%m-01', 'now')").fetchone()[0]


def left(con: sqlite3.Connection, settings: Llm) -> float:
    return settings.monthly_budget_usd - this_month(con) - sum(_set_aside)


@contextmanager
def set_aside(con: sqlite3.Connection, settings: Llm, most: float, after: str) -> Iterator[None]:
    """Keeps this much of the monthly limit until the real cost is recorded, so questions asked at the same time can't pass
    it together. If it doesn't fit, nothing may be sent: an AppError that ends with `after`."""
    with _lock:
        if most > left(con, settings):
            raise AppError(f"{limit_reached(settings)}{after}")
        _set_aside.append(most)
    try:
        yield
    finally:
        with _lock:
            _set_aside.remove(most)


def limit_reached(settings: Llm) -> str:
    return (f"This month's AI limit of ${settings.monthly_budget_usd:.2f} is used up. It starts again on the 1st,"
            " or raise monthly_budget_usd in config.local.toml.")


def owed(settings: Llm, error: LLMError, *sent: str) -> Usage:
    """What to log for a failed question. If nobody said what it cost, that's the most it can be."""
    return model_for(settings).most(*sent) if error.may_be_billed else error.usage


def ask(con: sqlite3.Connection, purpose: str, settings: Llm, send: Ask, system: str, schema: Mapping[str, Any],
        question: str) -> Answer:
    """Ask one question if the most it could cost still fits in the limit, and log what it did cost.

    An AppError means that nothing was sent, an LLMError that there was no usable answer.
    """
    model, sent = model_for(settings), (system, json.dumps(schema), question)
    with set_aside(con, settings, model.cost(model.most(*sent)), " Look up and the requests you made before still work."):
        try:
            answer = send(question)
        except LLMError as error:
            with con:
                record(con, purpose, settings, owed(settings, error, *sent))
            raise
        with con:
            record(con, purpose, settings, answer.usage)
        return answer


def record(con: sqlite3.Connection, purpose: str, settings: Llm, usage: Usage) -> None:
    con.execute("INSERT INTO cost_log (purpose, provider, model, tokens_in, tokens_out, cost_usd) VALUES (?, ?, ?, ?, ?, ?)",
                (purpose, settings.provider, settings.model, usage.tokens_in, usage.tokens_out,
                 model_for(settings).cost(usage)))


def carry_over(con: sqlite3.Connection, restored: sqlite3.Connection) -> None:
    """After an older backup took the place of `con`: what was paid since still counts for the monthly limit."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'cost_log'").fetchone():
        return  # from before the app used an AI
    columns = "purpose, provider, model, tokens_in, tokens_out, cost_usd, created_at"
    paid, known = (Counter(map(tuple, each.execute(f"SELECT {columns} FROM cost_log ORDER BY id"))) for each in (con, restored))
    with restored:
        restored.executemany(f"INSERT INTO cost_log ({columns}) VALUES (?, ?, ?, ?, ?, ?, ?)", (paid - known).elements())
