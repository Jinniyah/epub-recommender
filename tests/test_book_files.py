import struct
import zipfile

import pytest
from builders import CONTAINER_XML, make_epub

from epub_recommender.common import book_files
from epub_recommender.common.book_files import BookFileError, BookInfo, read_book


def epub_with(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as book:
        for name, data in files.items():
            book.writestr(name, data)
    return path


def test_details_and_cover_are_read(tmp_path):
    path = make_epub(tmp_path / "a.epub", title="Quiet & Loud", author="Ana Doe", series="Lakes", number="1.5",
                     description="<p>Fun</p>", cover=b"image")
    assert read_book(path) == BookInfo("Quiet & Loud", ("Ana Doe",), "<p>Fun</p>", "Lakes", "1.5", b"image")


def test_epub3_cover_in_a_subfolder_with_an_escaped_name_is_found(tmp_path):
    opf = """<package xmlns="http://www.idpf.org/2007/opf"><metadata/><manifest>
             <item id="x" href="../img/my%20cover.png" properties="svg cover-image"/></manifest></package>"""
    path = epub_with(tmp_path / "a.epub", {"META-INF/container.xml": CONTAINER_XML.replace("content.opf", "t/content.opf"),
                                           "t/content.opf": opf, "img/my cover.png": b"image"})
    assert read_book(path) == BookInfo(cover=b"image")


@pytest.mark.parametrize("name", ["a.mobi", "a.azw3"])
def test_other_formats_are_left_to_their_file_name(tmp_path, name):
    (tmp_path / name).write_bytes(b"anything")
    assert read_book(tmp_path / name) == BookInfo()


def test_damaged_file_is_reported(tmp_path):
    (tmp_path / "a.epub").write_bytes(b"not a zip")
    with pytest.raises(BookFileError, match="damaged"):
        read_book(tmp_path / "a.epub")


def test_password_protected_file_is_reported(tmp_path):
    path = make_epub(tmp_path / "a.epub", title="Quiet", author="Ana Doe")
    data = bytearray(path.read_bytes())
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # set the "encrypted" flag on every file
        at = data.find(signature)
        while at >= 0:
            data[at + offset] |= 1
            at = data.find(signature, at + 1)
    path.write_bytes(data)
    with pytest.raises(BookFileError, match="protected"):
        read_book(path)


@pytest.mark.parametrize("files", [{}, {"META-INF/container.xml": "<container/>"},
                                   {"META-INF/container.xml": CONTAINER_XML}])
def test_book_with_missing_parts_is_reported(tmp_path, files):
    with pytest.raises(BookFileError, match="missing"):
        read_book(epub_with(tmp_path / "a.epub", files))


def test_zip_bomb_is_stopped_even_when_it_lies_about_its_size(tmp_path):
    path = epub_with(tmp_path / "a.epub", {"META-INF/container.xml": b" " * (book_files.MAX_XML * 4)})
    with pytest.raises(BookFileError, match="too large"):
        read_book(path)
    data = bytearray(path.read_bytes())
    struct.pack_into("<I", data, data.find(b"PK\x01\x02") + 24, 10)  # claim 10 bytes
    path.write_bytes(data)
    with pytest.raises(BookFileError):
        read_book(path)


def test_book_with_too_many_files_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(book_files, "MAX_ENTRIES", 2)
    with pytest.raises(BookFileError, match="too many"):
        read_book(make_epub(tmp_path / "a.epub", title="Quiet", author="Ana Doe"))


@pytest.mark.parametrize("trick", [
    '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><container>&b;</container>',
    '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///C:/Windows/win.ini">]><container>&a;</container>',
])
def test_xml_that_expands_or_reads_other_files_is_refused(tmp_path, trick):
    with pytest.raises(BookFileError, match="unsafe"):
        read_book(epub_with(tmp_path / "a.epub", {"META-INF/container.xml": trick}))


def test_oversized_cover_is_dropped_but_details_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(book_files, "MAX_COVER", 10)
    info = read_book(make_epub(tmp_path / "a.epub", title="Quiet", author="Ana Doe", cover=b"x" * 11))
    assert info == BookInfo("Quiet", ("Ana Doe",))


def test_nothing_is_unpacked_and_the_book_is_not_changed(tmp_path):
    path = make_epub(tmp_path / "a.epub", title="Quiet", author="Ana Doe", cover=b"image")
    before = path.read_bytes()
    read_book(path)
    assert list(tmp_path.iterdir()) == [path] and path.read_bytes() == before
