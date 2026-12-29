"""Turns an untrusted cover into a small, clean JPEG (ADR-008)."""
from __future__ import annotations

import io

from PIL import Image

MAX_PIXELS = 50_000_000
FORMATS = ("JPEG", "PNG", "GIF", "WEBP")


def thumbnail(data: bytes, width: int = 400, height: int = 600) -> bytes | None:
    """A JPEG that fits in the given size, or None if this isn't a usable image. Never the original bytes."""
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:  # reads only the header
            if image.width * image.height > MAX_PIXELS:
                return None
            image.thumbnail((width, height))
            small = io.BytesIO()
            image.convert("RGB").save(small, "JPEG", quality=85)
            return small.getvalue()
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
        return None
