"""Builders for small synthetic library files. Tests use these, never real books or personal data (NFR14)."""
from __future__ import annotations

import csv
import json
import sqlite3
import zipfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

CONTAINER_XML = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

# The columns of a real Libib export, in order.
LIBIB_COLUMNS = (
    "id", "item_type", "title", "creators", "first_name", "last_name", "collection", "ean_isbn13", "upc_isbn10",
    "description", "publisher", "publish_date", "group", "tags", "notes", "price", "length", "number_of_discs",
    "number_of_players", "age_group", "ensemble", "aspect_ratio", "esrb", "rating", "review", "review_date",
    "status", "began", "completed", "added", "copies",
)

# One silent MP3 frame: MPEG-1 Layer III, 128 kbps, 44.1 kHz, about 26 ms.
SILENT_MP3_FRAME = b"\xff\xfb\x90\x64" + bytes(413)


def make_epub(path: Path, *, title: str, author: str, series: str | None = None, number: str | None = None,
              description: str = "", cover: bytes | None = None) -> Path:
    """Write a valid one-chapter EPUB. `cover` is the bytes of a JPEG image."""
    metadata = [f"<dc:title>{escape(title)}</dc:title>", f"<dc:creator>{escape(author)}</dc:creator>"]
    manifest = ['<item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>']
    if description:
        metadata.append(f"<dc:description>{escape(description)}</dc:description>")
    if series:
        metadata.append(f'<meta name="calibre:series" content={quoteattr(series)}/>')
    if number:
        metadata.append(f'<meta name="calibre:series_index" content={quoteattr(number)}/>')
    if cover:
        metadata.append('<meta name="cover" content="cover"/>')
        manifest.append('<item id="cover" href="cover.jpg" media-type="image/jpeg"/>')
    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package version="2.0" unique-identifier="id" xmlns="http://www.idpf.org/2007/opf">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="id">synthetic</dc:identifier><dc:language>en</dc:language>
    {"".join(metadata)}
  </metadata>
  <manifest>{"".join(manifest)}</manifest>
  <spine><itemref idref="chapter"/></spine>
</package>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as book:
        book.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)  # must be first and uncompressed
        book.writestr("META-INF/container.xml", CONTAINER_XML)
        book.writestr("content.opf", opf)
        book.writestr("chapter.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>1</title></head>'
                                       "<body><p>Synthetic text.</p></body></html>")
        if cover:
            book.writestr("cover.jpg", cover)
    return path


def make_audio_folder(folder: Path, *, title: str, author: str, chapters: int = 2, frames: int = 10,
                      extra: Mapping[str, str] | None = None, cover: bytes | None = None) -> Path:
    """Write a book folder of short silent MP3 chapters, tagged the way epub-to-audio tags them.

    `extra` adds ID3 text tags, `cover` is the bytes of a JPEG image, and 2,297 frames last a minute.
    """
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, chapters + 1):
        tags = {"TIT2": f"Chapter {number}", "TPE1": author, "TALB": title, "TRCK": str(number)} | dict(extra or {})
        (folder / f"{number:02d} - Chapter {number}.mp3").write_bytes(_id3(tags, cover) + SILENT_MP3_FRAME * frames)
    return folder


def make_libib_csv(path: Path, rows: Iterable[Mapping[str, str]]) -> Path:
    """Write a Libib export. Each row gives only the columns the test cares about."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, LIBIB_COLUMNS, restval="")
        writer.writeheader()
        for number, row in enumerate(rows, start=1):
            writer.writerow({"id": str(number), "item_type": "book", "copies": "1", **row})
    return path


def _id3(tags: Mapping[str, str], cover: bytes | None = None) -> bytes:
    """An ID3v2.3 header with UTF-16 text frames and an optional front cover."""
    bodies = {name: b"\x01" + text.encode("utf-16") for name, text in tags.items()}
    if cover:
        bodies["APIC"] = b"\x00image/jpeg\x00\x03\x00" + cover
    frames = b""
    for name, body in bodies.items():
        frames += name.encode("ascii") + len(body).to_bytes(4, "big") + b"\x00\x00" + body
    size = len(frames)
    return b"ID3\x03\x00\x00" + bytes((size >> shift) & 0x7F for shift in (21, 14, 7, 0)) + frames


def add_row(con: sqlite3.Connection, table: str, **values: object) -> int:
    """Insert one row and return its ID."""
    marks = ", ".join("?" * len(values))
    return con.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", tuple(values.values())).lastrowid


def add_work(con: sqlite3.Connection, title: str = "Quiet", **values: object) -> int:
    return add_row(con, "work", **{"title": title, "title_source": "filename", "title_key": title.lower()} | values)


def add_copy(con: sqlite3.Connection, **values: object) -> int:
    return add_row(con, "copy", **{"medium": "ebook", "collection": "Kindle"} | values)


def correct(con: sqlite3.Connection, work: int, **values: object) -> None:
    """Corrections by the reader, as if they were made just now."""
    for field, value in values.items():
        add_row(con, "correction", work_id=work, field=field, value=json.dumps(value), was="null", base="null")
