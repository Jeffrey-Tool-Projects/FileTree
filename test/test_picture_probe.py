"""Picture metadata uses verified file objects and bounded incremental reads."""

import io
import struct
import threading

from PIL import Image, features
import pytest

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.media_distribution import MalformedImageError, UnrecognizedImageError, VectorCanvas
from je_file_tree.gui.media_distribution import picture_dimensions
from je_file_tree.picture_probe import PictureHeaderLimitError, animation_hint, probe_picture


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
    canvas = _probe(data, ".svg", lambda _: pytest.fail("SVG handed to renderer"))
    assert canvas == VectorCanvas("345px", "91", None, (345, 91))
    assert _probe(b'<svg width="100%" viewBox="0 0 20 40"/>', ".svg") == VectorCanvas("100%", "", (0, 0, 20, 40), None)
    assert _probe(b'<svg width="20.00px" height="35.0"/>', ".svg").pixels == (20, 35)
    with pytest.raises(MalformedImageError):
        _probe(b"<svg", ".svg")
    with pytest.raises(UnrecognizedImageError):
        _probe(b'<!DOCTYPE svg [<!ENTITY a "345">]><svg width="&a;" height="91"/>', ".svg")


def test_svg_canvas_preserves_units_and_never_invents_pixels():
    data = b'<svg:svg xmlns:svg="http://www.w3.org/2000/svg" width="3cm" height=".25in" viewBox="-1, 2.5 3e1,40"/>'
    assert _probe(data, ".svg") == VectorCanvas("3cm", ".25in", (-1, 2.5, 30, 40), None)
    assert _probe(b"<svg/>", ".svg") == VectorCanvas("", "", None, None)
    assert _probe(b'<svg width="50.1" height="30"/>', ".svg").pixels is None
    assert _probe(b'<svg width="20.000000000000000001" height="30"/>', ".svg").pixels is None
    bad = b'<svg width="' + b'1' * 10000 + b'" height="1e999" viewBox="0 0 1 1e999"/>'
    assert _probe(bad, ".svg") == VectorCanvas("", "", None, None)
    with pytest.raises(UnrecognizedImageError):
        _probe(b"<html/>", ".svg")


@pytest.mark.parametrize("bitmap", ["png", "bmp"])
def test_icon_fallback_verifies_largest_entry_without_decoding(monkeypatch, bitmap):
    buffer = io.BytesIO()
    Image.new("RGBA", (256, 256)).save(buffer, "ICO", sizes=[(16, 16), (256, 256)], bitmap_format=bitmap)
    monkeypatch.setattr(Image, "open", lambda *args, **kwargs: pytest.fail("icon handed to decoder"))
    data = buffer.getvalue()
    assert _probe(data, ".ico", lambda _: (-1, -1)) == (256, 256)
    with pytest.raises(MalformedImageError):
        _probe(data[:-1], ".ico", lambda _: (-1, -1))
    with pytest.raises(MalformedImageError):
        _probe(data[:22] + b"\xfe" + data[23:], ".ico", lambda _: (-1, -1))


def test_png_fallback_validates_header_checksum(monkeypatch):
    buffer = io.BytesIO()
    Image.new("RGB", (123, 45)).save(buffer, "PNG")
    monkeypatch.setattr("je_file_tree.picture_probe._pillow", lambda _: None)
    data = buffer.getvalue()
    assert _probe(data, ".png", lambda _: (-1, -1)) == (123, 45)
    with pytest.raises(MalformedImageError):
        _probe(data[:19] + b"\xff" + data[20:], ".png", lambda _: (-1, -1))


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
    with pytest.raises(UnrecognizedImageError):
        _probe(b"invalid", ".jpeg", lambda _: (-1, -1))

    class BrokenStream(io.BytesIO):
        def read(self, _n=-1):
            raise PermissionError

    with pytest.raises(PermissionError):
        probe_picture(BrokenStream(), 100, ".png", threading.Event(), lambda _: (-1, -1))


def _tiff_with_subfile_type(value: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (160, 120)).save(buffer, "TIFF", tiffinfo={254: value})
    return buffer.getvalue()


@pytest.mark.parametrize("suffix", [".nef", ".dng"])
def test_raw_preview_size_is_unknown_but_a_main_first_image_is_kept(qapp, suffix):
    assert _probe(_tiff_with_subfile_type(1), suffix) is None, "a 160x120 preview is not the photo's size"
    assert _probe(_tiff_with_subfile_type(0), suffix) == (160, 120)
    assert _probe(_tiff_with_subfile_type(1), ".tif") == (160, 120), "ordinary TIFF keeps its first image"


def test_gif_whose_first_frame_exceeds_the_header_read_is_still_animated():
    noise = Image.effect_noise((400, 400), 120).convert("RGB")
    buffer = io.BytesIO()
    noise.save(buffer, "GIF", save_all=True, append_images=[noise.rotate(90), noise.rotate(180)])
    assert buffer.tell() > 256 << 10
    assert animation_hint(buffer, ".gif")
    still = io.BytesIO()
    noise.save(still, "GIF")
    assert not animation_hint(still, ".gif")
    assert not animation_hint(io.BytesIO(buffer.getvalue()[:still.tell() // 2]), ".gif"), "a cut file is no animation"


@pytest.mark.parametrize("suffix", [".tif", ".tiff", ".dng"])
def test_tiff_headers_are_read_by_pillow_never_by_the_qt_plugin(suffix):
    def qt(_data):
        pytest.fail("Qt's TIFF plugin crashed on Linux; TIFF headers go to Pillow")

    assert _probe(_tiff_with_subfile_type(0), suffix, qt) == (160, 120)
