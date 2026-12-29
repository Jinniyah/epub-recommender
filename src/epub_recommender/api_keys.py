"""The AI provider's API key, kept in Windows Credential Manager and nowhere else (ADR-008)."""
from __future__ import annotations

import keyring

from . import logs
from .errors import AppError

SERVICE = "epub-recommender"


def save(provider: str, key: str) -> None:
    key = key.strip()
    if not key:
        raise AppError("No key was entered, so nothing was saved.")
    logs.hide(key)
    keyring.set_password(SERVICE, provider, key)


def get(provider: str) -> str:
    key = keyring.get_password(SERVICE, provider)
    if not key:
        raise AppError(f"No {provider} API key is saved yet. Run: run.bat set-key {provider}")
    logs.hide(key)
    return key
