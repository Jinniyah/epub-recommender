"""Reads config/config.local.toml. Settings only: the API key lives in Windows Credential Manager (api_keys.py).

Each class below mirrors one table of config/config.example.toml, which explains the settings.
"""
from __future__ import annotations

import math
import tomllib
from dataclasses import MISSING, dataclass, field, fields
from pathlib import Path, PureWindowsPath
from typing import Any, get_type_hints

from .errors import AppError
from .profiles import AUDIENCES, RATINGS

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.local.toml"
PROVIDERS = ("openai", "gemini")
CHOICES = {
    "type": ("ebook", "audiobook"),
    "role": ("normal", "cleaned", "audio_output", "audiobook"),
    "layout": ("file_per_book", "folder_per_book"),
    "provider": PROVIDERS,
    "highest_rating": RATINGS,
}
KINDS = {
    str: "text in quotes",
    bool: "true or false",
    int: "a whole number",
    float: "a number",
    tuple[str, ...]: "a list of texts",
    dict[str, bool]: "a table of true/false values",
}


@dataclass(frozen=True)
class Library:
    root: str
    exclude: tuple[str, ...] = ()
    skip_extensions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Source:
    label: str
    path: str  # inside the library root
    type: str
    role: str
    collection: str
    layout: str = "file_per_book"
    skip_dirs: tuple[str, ...] = ()
    skip_name_patterns: tuple[str, ...] = ()
    enabled: bool = True


@dataclass(frozen=True)
class Libib:
    export_path: str = ""
    skip_tags: tuple[str, ...] = ()
    physical_format_tags: tuple[str, ...] = ()
    condition_tags: tuple[str, ...] = ()
    include_tags: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class Preferences:
    likes: tuple[str, ...] = ()
    turn_offs: tuple[str, ...] = ()
    loved_books: tuple[str, ...] = ()
    audiences: tuple[str, ...] = ("young adult", "new adult", "adult")
    highest_rating: str = RATINGS[-1]


@dataclass(frozen=True)
class Llm:
    provider: str = "openai"
    model: str = "gpt-6-luna"
    monthly_budget_usd: float = 10.0
    rerank: bool = False


@dataclass(frozen=True)
class App:
    port: int = 0
    backups_to_keep: int = 7
    prefer_cleaned: bool = False
    daily_picks: tuple[str, ...] = ("science fiction", "fantasy", "mystery or suspense")


@dataclass(frozen=True)
class Config:
    library: Library
    sources: tuple[Source, ...]
    libib: Libib
    preferences: Preferences
    llm: Llm
    app: App


def load(path: Path = CONFIG_PATH) -> Config:
    """Read and check the settings. Anything wrong or misspelled is an AppError, never silently ignored."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may add a BOM
    except FileNotFoundError:
        raise AppError(f"There is no settings file yet. Copy config.example.toml to {path} and edit it.") from None
    except UnicodeDecodeError:
        raise AppError(f"{path.name} isn't saved as UTF-8. Save it again with UTF-8 encoding.") from None
    except tomllib.TOMLDecodeError as error:
        raise AppError(f"{path.name} can't be read: {error}. "
                       r"Windows paths need single quotes, like 'F:\Books'.") from None

    tables = {"library": Library, "libib": Libib, "preferences": Preferences, "llm": Llm, "app": App}
    if unknown := set(raw) - set(tables) - {"sources"}:
        raise AppError(f"{path.name} has a section or setting it doesn't know: {', '.join(sorted(unknown))}.")
    sources = raw.get("sources", [])
    if not isinstance(sources, list) or not sources:
        raise AppError(f"{path.name} needs at least one [[sources]] section.")
    config = Config(sources=tuple(_read(Source, table, f"[[sources]] number {n}") for n, table in enumerate(sources, 1)),
                    **{name: _read(cls, raw.get(name, {}), f"[{name}]") for name, cls in tables.items()})
    _check(config)
    return config


def _read(cls: type, table: Any, where: str) -> Any:
    """Build one settings class from its TOML table, checking names, types and allowed values."""
    if not isinstance(table, dict):
        raise AppError(f"{where} must be a section of settings.")
    if unknown := set(table) - {f.name for f in fields(cls)}:
        raise AppError(f"{where} has a setting it doesn't know: {', '.join(sorted(unknown))}. Check the spelling.")
    kinds = get_type_hints(cls)
    values = {}
    for f in fields(cls):
        if f.name not in table:
            if f.default is MISSING and f.default_factory is MISSING:
                raise AppError(f"{where} is missing {f.name}.")
            continue
        value, kind = table[f.name], kinds[f.name]
        if not _fits(value, kind):
            raise AppError(f"{where}: {f.name} must be {KINDS[kind]}.")
        if f.name in CHOICES and value not in CHOICES[f.name]:
            raise AppError(f"{where}: {f.name} must be one of: {', '.join(CHOICES[f.name])}.")
        values[f.name] = tuple(value) if isinstance(value, list) else value
    return cls(**values)


def _fits(value: Any, kind: Any) -> bool:
    if kind == tuple[str, ...]:
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    if kind == dict[str, bool]:
        return isinstance(value, dict) and all(isinstance(item, bool) for item in value.values())
    if kind is float:
        return type(value) in (int, float)
    return type(value) is kind  # exact, because True is also an int in Python


def _check(config: Config) -> None:
    if not PureWindowsPath(config.library.root).is_absolute():
        raise AppError(r"[library]: root must be a full path, like 'F:\Books'.")
    labels = [source.label for source in config.sources]
    for source in config.sources:
        folder = PureWindowsPath(source.path)
        if not folder.parts or folder.anchor or ".." in folder.parts:
            raise AppError(f"Source \"{source.label}\": path must be a folder inside the library root.")
        if labels.count(source.label) > 1:
            raise AppError(f"Two sources are both called \"{source.label}\". Give each its own label.")
    audiences = config.preferences.audiences
    if not audiences or not set(audiences) <= set(AUDIENCES):
        raise AppError(f"[preferences]: audiences needs one or more of: {', '.join(AUDIENCES)}.")
    if not (math.isfinite(config.llm.monthly_budget_usd) and config.llm.monthly_budget_usd >= 0):
        raise AppError("[llm]: monthly_budget_usd must be 0 or more.")
    if not 0 <= config.app.port <= 65535:
        raise AppError("[app]: port must be between 0 and 65535.")
    if config.app.backups_to_keep < 1:
        raise AppError("[app]: backups_to_keep must be 1 or more.")
