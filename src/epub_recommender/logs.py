"""The app's log file. API keys are removed from every line, tracebacks included (ADR-008).

Never pass prompts, AI replies or book text to a logger. Log IDs, counts and timings instead.
"""
from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parents[2] / "logs" / "recommender.log"
KEY_SHAPES = re.compile(r"\b(?:sk-[\w-]{8,}|AIza[\w-]{8,})|(?<=Bearer )\S+")
CHATTY = ("openai", "httpx", "httpx2", "httpcore", "httpcore2", "google_genai")  # these can log whole requests

_secrets: set[str] = set()


def hide(secret: str) -> None:
    """Keep this exact text out of the log from now on."""
    if secret:
        _secrets.add(secret)


def redact(text: str) -> str:
    for secret in _secrets:
        text = text.replace(secret, "[hidden]")
    return KEY_SHAPES.sub("[hidden]", text)


class _RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))  # the finished line, so arguments and tracebacks are covered


def start(path: Path = LOG_PATH) -> None:
    """Send log messages to a file, keeping at most about 4 MB. Safe to call again."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    handler.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    stop()
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in CHATTY:
        logging.getLogger(name).setLevel(logging.WARNING)


def stop() -> None:
    """Close the log file."""
    root = logging.getLogger()
    for old in [handler for handler in root.handlers if isinstance(handler.formatter, _RedactingFormatter)]:
        root.removeHandler(old)
        old.close()
