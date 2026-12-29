"""Reads details from the tags of an audiobook's files without trusting them (ADR-008)."""
from __future__ import annotations

import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from tinytag import TinyTag, TinyTagException

from .book_files import MAX_COVER, BookFileError
from .normalize import author_key

MIN_SIZE = 1000  # bytes. A failed download leaves a short error message instead of a chapter
NARRATED_BY = re.compile(r"\s*(?:narrated|read) by:?\s+([^\r\n]{1,200})", re.IGNORECASE)


@dataclass(frozen=True)
class AudioInfo:
    narrator: str | None = None
    minutes: int = 0  # within about 3%
    cover: bytes | None = None  # unchecked; pass it to images.thumbnail


def read_audiobook(files: Sequence[Path], author: str | None) -> AudioInfo:
    """Read a book from its audio files, in order.

    Opening every chapter of every book takes a quarter of an hour, so the length is worked out from the
    first, middle and last file and the total size.
    """
    sizes = {file: file.stat().st_size for file in files}
    if failed := [file for file, size in sizes.items() if size < MIN_SIZE]:
        raise _damaged(*failed)
    sample = [files[place] for place in sorted({0, len(files) // 2, len(files) - 1})]
    tags = [_read(file, image=file == files[0]) for file in sample]
    seconds = sum(tag.duration for tag in tags)
    total = seconds * sum(sizes.values()) / sum(sizes[file] for file in sample)
    image = tags[0].images.any
    cover = image.data if image and len(image.data) <= MAX_COVER else None
    return AudioInfo(_narrator(tags[0], author), max(1, round(total / 60)), cover)


def _read(file: Path, image: bool) -> TinyTag:
    try:
        tag = TinyTag.get(file, image=image)
    except (TinyTagException, ValueError, EOFError, LookupError, struct.error) as error:
        raise _damaged(file) from error
    if not tag.duration:  # it reads what it can from a damaged file and doesn't complain
        raise _damaged(file)
    return tag


def _damaged(*files: Path) -> BookFileError:
    more = f" (and {len(files) - 1} more)" if len(files) > 1 else ""
    return BookFileError(f"{files[0].name}{more} is damaged or protected")


def _narrator(tag: TinyTag, author: str | None) -> str | None:
    """Stores put the narrator in different tags. "Narrated by" is certain, otherwise it's an artist who isn't the author."""
    values = tag.as_dict()
    texts = [text for name in ("albumartist", "composer", "comment") for text in values.get(name, [])]
    for text in texts:
        if found := NARRATED_BY.match(text):
            return found[1].strip()
    if not author:
        return None
    words = set(author_key(author).split())
    for text in [text for name in ("albumartist", "composer") for text in values.get(name, [])]:
        if text.strip() and not words & set(author_key(text).split()):
            return text.strip()[:200]
    return None
