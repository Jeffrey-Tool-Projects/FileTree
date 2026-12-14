"""Picture metadata uses verified file objects and bounded incremental reads."""

import io
import struct
import threading

from PIL import Image, features
import pytest

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.gui.media_distribution import picture_dimensions
from je_file_tree.picture_probe import PictureHeaderLimitError, probe_picture


def _probe(data, suffix, callback=picture_dimensions):
    return probe_picture(io.BytesIO(data), len(data), suffix, threading.Event(), callback)


def test_picture_larger_than_32_mib_stops_after_the_first_header(qapp, tmp_path):
    path = tmp_path / "wide.png"
    Image.new("RGB", (800, 360)).save(path)
    with path.open("r+b") as stream:
        stream.truncate(40 << 20)
        assert probe_picture(stream, path.stat().st_size, ".png", threading.Event(), picture_dimensions) == (800, 360)
        assert stream.tell() == 64 << 10


def test_late_jpeg_dimensions_stop_after_the_second_prefix(qapp):
    buffer = io.BytesIO()
    Image.new("RGB", (640, 320)).save(buffer, "JPEG")
    jpeg = buffer.getvalue()
    metadata = (bytes.fromhex("ff e2 80 02") + bytes(32768)) * 2
    data = jpeg[:2] + metadata + jpeg[2:] + bytes(1 << 20)
    stream = io.BytesIO(data)
    assert probe_picture(stream, len(data), ".jpg", threading.Event(), picture_dimensions) == (640, 320)
    assert stream.tell() == 256 << 10


@pytest.mark.parametrize("suffix", [".tif", ".bmp", ".webp"])
def test_pillow_fallback_reads_only_the_dimensions(suffix, monkeypatch):
    buffer = io.BytesIO()
    Image.new("RGB", (450, 268)).save(buffer, Image.registered_extensions()[suffix])
    monkeypatch.setattr(Image.Image, "load", lambda *args: pytest.fail("pixel data requested"))
    assert _probe(buffer.getvalue(), suffix, lambda _: (-1, -1)) == (450, 268)


def test_psd_dimensions_without_rendering_layers():
    header = struct.pack(">4sH6xHIIHH", b"8BPS", 1, 3, 1080, 1920, 8, 3)
    assert _probe(header + bytes(14), ".psd", lambda _: (-1, -1)) == (1920, 1080)


@pytest.mark.skipif(not features.check("avif"), reason="AVIF encoder unavailable")
def test_avif_dimensions_from_a_real_image(qapp):
    data = io.BytesIO()
    Image.new("RGB", (300, 200)).save(data, "AVIF")
    assert _probe(data.getvalue(), ".avif") == (300, 200)


def _box(tag, data):
    return struct.pack(">I4s", 8 + len(data), tag) + data


@pytest.mark.parametrize("wide", [False, True])
def test_primary_heif_image_uses_its_own_spatial_extent(qapp, wide):
    properties = _box(b"ispe", struct.pack(">III", 0, 80, 45)) + _box(b"ispe", struct.pack(">III", 0, 3840, 2160))
    item_format = ">IBH" if wide else ">HBB"
    associations = (struct.pack(">II", 0x01000001 if wide else 0, 2) + struct.pack(item_format, 1, 1, 1)
                    + struct.pack(item_format, 2, 1, 0x8002 if wide else 0x82))
    primary = struct.pack(">II", 1 << 24, 2) if wide else struct.pack(">IH", 0, 2)
    iprp = _box(b"iprp", _box(b"ipco", properties) + _box(b"ipma", associations))
    data = _box(b"ftyp", b"heic" + bytes(4)) + _box(b"meta", bytes(4) + _box(b"pitm", primary) + iprp)
    assert _probe(data, ".heic") == (3840, 2160)


def test_svg_only_reads_the_root_and_rejects_entities():
    data = b'<svg xmlns="http://www.w3.org/2000/svg" width="345px" height="91"><image href="missing.png"/></svg>'
    assert _probe(data, ".svg", lambda _: pytest.fail("SVG handed to renderer")) == (345, 91)
    assert _probe(b'<svg width="100%" viewBox="0 0 20 40"/>', ".svg") is None
    assert _probe(b'<svg width="20.00px" height="35.0"/>', ".svg") == (20, 35)
    with pytest.raises(ValueError):
        _probe(b"<svg", ".svg")
    with pytest.raises(ValueError):
        _probe(b'<!DOCTYPE svg [<!ENTITY a "345">]><svg width="&a;" height="91"/>', ".svg")


def test_large_headers_are_progressive_and_cancellable():
    reads = []
    cancel = threading.Event()

    def stop(data):
        reads.append(len(data))
        if len(reads) == 2:
            cancel.set()
        return -1, -1

    stream = io.BytesIO(bytes(5 << 20))
    with pytest.raises(ArchiveCancelledError):
        probe_picture(stream, 5 << 20, ".jpg", cancel, stop)
    assert reads == [64 << 10, 256 << 10] and stream.tell() == 256 << 10
    stream.seek(0)
    with pytest.raises(PictureHeaderLimitError):
        probe_picture(stream, 5 << 20, ".jpg", threading.Event(), lambda _: (-1, -1))
    assert stream.tell() == 4 << 20


def test_unsupported_malformed_and_source_read_errors_are_distinct():
    assert _probe(b"unknown", ".raw", lambda _: (-1, -1)) is None
    with pytest.raises(ValueError):
        _probe(b"invalid", ".jpeg", lambda _: (-1, -1))

    class BrokenStream(io.BytesIO):
        def read(self, _n=-1):
            raise PermissionError

    with pytest.raises(PermissionError):
        probe_picture(BrokenStream(), 100, ".png", threading.Event(), lambda _: (-1, -1))
