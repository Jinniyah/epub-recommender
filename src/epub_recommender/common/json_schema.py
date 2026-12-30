"""Builds JSON schemas from the few parts that the AI services' strict modes support: no lengths, ranges or patterns."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

Schema = dict[str, Any]

TEXT: Schema = {"type": "string"}
NUMBER: Schema = {"type": "number"}
YES_OR_NO: Schema = {"type": "boolean"}
LEVEL: Schema = {"type": "integer", "enum": [0, 1, 2, 3]}


def one_of(values: Iterable[str]) -> Schema:
    return {"type": "string", "enum": list(values)}


def list_of(item: Schema) -> Schema:
    return {"type": "array", "items": item}


def record(**fields: Schema) -> Schema:
    """Strict mode needs every field listed as required, and no others allowed."""
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def without_repeats(items: list[Any]) -> list[Any]:
    """The schema can't ask for this. Works on lists and objects too, unlike a set."""
    return [item for place, item in enumerate(items) if item not in items[:place]]
