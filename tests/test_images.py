import io
import struct
import zlib

import pytest
from PIL import Image

from epub_recommender.common.images import thumbnail


def image(size=(1200, 1800), mode="RGB", kind="PNG"):
    data = io.BytesIO()
    Image.new(mode, size).save(data, kind)
    return data.getvalue()


@pytest.mark.parametrize(("mode", "kind"), [("RGB", "JPEG"), ("RGBA", "PNG"), ("P", "GIF"), ("CMYK", "JPEG"),
                                            ("RGBA", "WEBP")])
def test_covers_become_small_jpegs_with_their_shape_kept(mode, kind):
    with Image.open(io.BytesIO(thumbnail(image(mode=mode, kind=kind)))) as small:
        assert (small.format, small.size) == ("JPEG", (400, 600))


@pytest.mark.parametrize("side", [8_000, 100_000])
def test_image_with_a_huge_stated_size_is_refused_without_decoding(side):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    header = struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)
    assert thumbnail(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", b"") + chunk(b"IEND", b"")) is None


@pytest.mark.parametrize("data", [b"", b"not an image", b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                                  image()[:200], image(size=(5, 5), kind="BMP"), image(size=(5, 5), kind="TIFF")])
def test_anything_else_gives_no_cover(data):
    assert thumbnail(data) is None
