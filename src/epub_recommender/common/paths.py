"""Keeps file access inside the folders the reader chose (ADR-008)."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


def resolve_inside(path: Path, roots: Iterable[Path]) -> Path:
    """The real location of `path`, or ValueError if it isn't inside one of `roots`.

    Links and ".." are followed first. Use the returned path, not the original.
    """
    if not path.is_absolute():
        raise ValueError("The path must be a full path")
    real = path.resolve()
    if any(":" in part for part in real.parts[1:]):  # "book.epub:hidden" is a second stream inside the file
        raise ValueError("The path has a colon in a file name")
    for root in roots:
        real_root = root.resolve()
        if real != real_root and real.is_relative_to(real_root):
            return real
    raise ValueError("The path is outside the allowed folders")
