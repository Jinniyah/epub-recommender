"""The synthetic files must look like the real thing, or every test built on them proves nothing."""
import csv
import xml.etree.ElementTree as ET
import zipfile

from builders import make_audio_folder, make_epub, make_libib_csv

DC = "{http://purl.org/dc/elements/1.1/}"


def test_epub_has_mimetype_first_and_readable_metadata(tmp_path):
    path = make_epub(tmp_path / "Doe, Ana — Test & Try #01 — A B.epub", title="A <B>", author="Ana Doé",
                     series='The "Test" & Try', number="1", cover=b"jpeg")
    with zipfile.ZipFile(path) as book:
        first = book.infolist()[0]
        assert (first.filename, first.compress_type) == ("mimetype", zipfile.ZIP_STORED)
        assert book.read("cover.jpg") == b"jpeg"
        opf = ET.fromstring(book.read("content.opf"))
    assert opf.findtext(f".//{DC}title") == "A <B>"
    assert opf.findtext(f".//{DC}creator") == "Ana Doé"
    metas = {m.get("name"): m.get("content") for m in opf.iter("{http://www.idpf.org/2007/opf}meta")}
    assert metas == {"calibre:series": 'The "Test" & Try', "calibre:series_index": "1", "cover": "cover"}


def test_audio_folder_has_one_tagged_file_per_chapter(tmp_path):
    folder = make_audio_folder(tmp_path / "Doe, Ana — Quiet", title="Quiet", author="Ana Doe", chapters=3)
    files = sorted(folder.iterdir())
    assert [f.name for f in files] == [f"{n:02d} - Chapter {n}.mp3" for n in (1, 2, 3)]
    data = files[0].read_bytes()
    size = sum(byte << shift for byte, shift in zip(data[6:10], (21, 14, 7, 0), strict=True))
    assert data[:3] == b"ID3" and data[10 + size:][:2] == b"\xff\xfb"  # audio starts right after the tags
    assert "Quiet".encode("utf-16") in data


def test_libib_csv_has_every_column_and_keeps_given_values(tmp_path):
    path = make_libib_csv(tmp_path / "libib.csv", [{"title": "Quiet", "tags": "paperback, used", "status": " Completed"}])
    with path.open(encoding="utf-8", newline="") as file:
        [row] = csv.DictReader(file)
    assert len(row) == 31
    assert (row["title"], row["tags"], row["status"], row["notes"]) == ("Quiet", "paperback, used", " Completed", "")
