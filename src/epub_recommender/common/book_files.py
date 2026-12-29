"""Reads details from inside a book file without trusting it (ADR-008, FR137).

Everything stays in memory with a size limit; nothing is unpacked to disk.
"""
from __future__ import annotations

import posixpath
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

MB = 1024 * 1024
MAX_ENTRIES = 20_000
MAX_XML = 5 * MB
MAX_COVER = 20 * MB
OPF = "{http://www.idpf.org/2007/opf}"
DC = "{http://purl.org/dc/elements/1.1/}"
CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"


class BookFileError(ValueError):
    """The file is damaged, protected or unsafe to read. The message is safe to show."""


@dataclass(frozen=True)
class BookInfo:
    """What the file says about itself. Untrusted: sanitize `description` before showing it."""
    title: str | None = None
    authors: tuple[str, ...] = ()
    description: str | None = None
    series: str | None = None
    number: str | None = None
    cover: bytes | None = None  # unchecked; pass it to images.thumbnail


def read_book(path: Path) -> BookInfo:
    """Read an EPUB. Other formats give an empty BookInfo, so the file name is all we know about them."""
    if path.suffix.lower() != ".epub":
        return BookInfo()
    try:
        with zipfile.ZipFile(path) as book:
            if len(book.infolist()) > MAX_ENTRIES:
                raise BookFileError("The book has too many files inside it")
            return _read_epub(book)
    except (zipfile.BadZipFile, zlib.error, EOFError, ParseError, NotImplementedError, RuntimeError) as error:
        raise BookFileError("The book is damaged or protected") from error  # RuntimeError: password needed
    except DefusedXmlException as error:
        raise BookFileError("The book contains unsafe XML") from error


def _read_epub(book: zipfile.ZipFile) -> BookInfo:
    container = fromstring(_read(book, "META-INF/container.xml", MAX_XML))
    rootfile = container.find(f".//{CONTAINER}rootfile")
    opf_path = rootfile.get("full-path", "") if rootfile is not None else ""
    package = fromstring(_read(book, opf_path, MAX_XML))
    metas = {meta.get("name"): meta.get("content") for meta in package.iter(f"{OPF}meta") if meta.get("name")}
    return BookInfo(
        title=_text(package.find(f".//{DC}title")),
        authors=tuple(name for creator in package.iter(f"{DC}creator") if (name := _text(creator))),
        description=_text(package.find(f".//{DC}description")),
        series=metas.get("calibre:series"),
        number=metas.get("calibre:series_index"),
        cover=_cover(book, package, posixpath.dirname(opf_path), metas.get("cover")),
    )


def _cover(book: zipfile.ZipFile, package: Element, folder: str, cover_id: str | None) -> bytes | None:
    """The cover image, or None. A bad cover never costs us the rest of the details."""
    for item in package.iter(f"{OPF}item"):
        if "cover-image" in item.get("properties", "").split() or (cover_id and item.get("id") == cover_id):
            try:
                return _read(book, posixpath.normpath(posixpath.join(folder, unquote(item.get("href", "")))), MAX_COVER)
            except (BookFileError, zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
                return None
    return None


def _read(book: zipfile.ZipFile, name: str, limit: int) -> bytes:
    try:
        with book.open(name) as file:
            data = file.read(limit + 1)  # counts real bytes, because the size a zip states can be false
    except KeyError:
        raise BookFileError("The book is missing a file it needs") from None
    if len(data) > limit:
        raise BookFileError("A file inside the book is too large")
    return data


def _text(element: Element | None) -> str | None:
    return ("".join(element.itertext()).strip() or None) if element is not None else None
