import io
from pathlib import Path

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pillow_heif import register_heif_opener

from app import uploads
from app.settings import REPO_ROOT, Settings
from app.uploads import (
    CorruptImage,
    FileTooLarge,
    ImageTooBig,
    UnsupportedType,
    store_upload,
)

register_heif_opener()

MARKER = b"SECRET-CAMERA-MARKER"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def gps_exif(orientation: int = 1) -> Image.Exif:
    exif = Image.Exif()
    exif[0x010F] = MARKER.decode()  # Make
    exif[0x0112] = orientation
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (51.0, 30.0, 26.0)
    gps[3], gps[4] = "W", (0.0, 7.0, 39.0)
    return exif


def photo(width: int = 40, height: int = 20) -> Image.Image:
    """Left half red, right half blue: lets tests see whether the picture was rotated."""
    im = Image.new("RGB", (width, height), (0, 0, 255))
    im.paste((255, 0, 0), (0, 0, width // 2, height))
    return im


def encode(im: Image.Image, fmt: str, **kwargs: object) -> bytes:
    buf = io.BytesIO()
    im.save(buf, fmt, **kwargs)
    return buf.getvalue()


def assert_clean(path: Path) -> None:
    with Image.open(path) as stored:
        assert stored.format == "PNG"
        assert len(stored.getexif()) == 0
        assert not stored.getexif().get_ifd(0x8825)
        assert not stored.info  # no text chunks, icc_profile, exif or xmp
    raw = path.read_bytes()
    for needle in (MARKER, b"Exif", b"GPS", b"<x:xmpmeta", b"eXIf", b"tEXt", b"iTXt"):
        assert needle not in raw


def test_jpeg_with_gps_is_stored_without_metadata(settings: Settings) -> None:
    data = encode(photo(), "JPEG", exif=gps_exif(), xmp=b"<x:xmpmeta>" + MARKER + b"</x:xmpmeta>")
    # The test photo really carries GPS, so the assertion below means something.
    assert Image.open(io.BytesIO(data)).getexif().get_ifd(0x8825)
    assert MARKER in data

    result = store_upload(data, settings)

    assert result.source_format == "jpeg"
    assert (result.width, result.height) == (40, 20)
    assert_clean(result.path)


def test_exif_rotation_is_applied_before_it_is_dropped(settings: Settings) -> None:
    data = encode(photo(40, 20), "JPEG", exif=gps_exif(orientation=6), quality=95)
    result = store_upload(data, settings)
    assert (result.width, result.height) == (20, 40)  # turned upright
    assert_clean(result.path)
    with Image.open(result.path) as stored:
        top = stored.getpixel((10, 2))
        bottom = stored.getpixel((10, 37))
    # Orientation 6 = rotate 90 degrees clockwise to view: the red left half ends up on top.
    assert top[0] > 200 > top[2]
    assert bottom[2] > 200 > bottom[0]


def test_png_text_chunks_and_icc_profile_are_dropped(settings: Settings) -> None:
    info = PngInfo()
    info.add_text("Comment", MARKER.decode())
    info.add_itxt("XML:com.adobe.xmp", "<x:xmpmeta>" + MARKER.decode() + "</x:xmpmeta>")
    data = encode(photo(), "PNG", pnginfo=info, exif=gps_exif(), icc_profile=b"\x00" * 128)
    assert MARKER in data
    result = store_upload(data, settings)
    assert result.source_format == "png"
    assert_clean(result.path)


def test_png_transparency_is_flattened_onto_white(settings: Settings) -> None:
    data = encode(Image.new("RGBA", (4, 4), (0, 0, 0, 0)), "PNG")
    result = store_upload(data, settings)
    with Image.open(result.path) as stored:
        assert stored.mode == "RGB"
        assert stored.getpixel((1, 1)) == (255, 255, 255)


def test_heic_with_gps_is_stored_without_metadata(settings: Settings) -> None:
    data = encode(photo(), "HEIF", exif=gps_exif().tobytes(), quality=90)
    with Image.open(io.BytesIO(data)) as heic:
        assert heic.getexif().get_ifd(0x8825)  # the HEIC really carries GPS
    result = store_upload(data, settings)
    assert result.source_format == "heic"
    assert_clean(result.path)


def test_stored_under_data_dir_with_random_name(settings: Settings) -> None:
    data = encode(photo(), "PNG")
    first = store_upload(data, settings)
    second = store_upload(data, settings)
    assert first.path != second.path
    assert first.path.parent == settings.data_dir / "uploads"
    assert first.path.suffix == ".png"
    assert not list(first.path.parent.glob("*.tmp"))  # no temp files left behind
    assert not first.path.is_relative_to(REPO_ROOT)


def test_too_large_is_rejected_before_decoding(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_a: object, **_k: object) -> None:
        raise AssertionError("must not decode an oversized file")

    monkeypatch.setattr(uploads.Image, "open", fail)
    with pytest.raises(FileTooLarge):
        store_upload(b"\x89PNG\r\n\x1a\n" + b"\0" * uploads.MAX_UPLOAD_BYTES, settings)


def test_file_at_the_limit_is_still_checked_not_size_rejected(settings: Settings) -> None:
    data = b"\x89PNG\r\n\x1a\n" + b"\0" * (uploads.MAX_UPLOAD_BYTES - 8)
    assert len(data) == uploads.MAX_UPLOAD_BYTES
    with pytest.raises(CorruptImage):  # passes the size check, then fails to decode
        store_upload(data, settings)


@pytest.mark.parametrize(
    "data",
    [
        b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n",
        b"GIF89a\x01\x00\x01\x00\x00\x00\x00;",
        b"RIFF\x24\x00\x00\x00WEBPVP8 ",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"not an image at all",
        b"",
        b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1",  # AVIF is not on the list
        b"\x00\x00\x00\x1cftypmif1\x00\x00\x00\x00mif1avifmiaf",  # AVIF with the shared brand
    ],
)
def test_other_types_are_rejected(settings: Settings, data: bytes) -> None:
    with pytest.raises(UnsupportedType):
        store_upload(data, settings)
    assert not (settings.data_dir / "uploads").exists()


def test_sniff_heic_brands() -> None:
    assert uploads.sniff_format(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1") == "heic"
    # Shared major brand `mif1` counts as HEIC only with a HEVC brand in the compatible list.
    assert uploads.sniff_format(b"\x00\x00\x00\x1cftypmif1\x00\x00\x00\x00mif1heicmiaf") == "heic"
    assert uploads.sniff_format(b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00mif1miaf") is None


def test_type_comes_from_the_bytes_not_a_name(settings: Settings) -> None:
    gif = encode(photo(), "GIF")
    with pytest.raises(UnsupportedType):
        store_upload(gif, settings)  # a GIF is rejected whatever the client calls it


def test_truncated_and_corrupt_files_are_rejected(settings: Settings) -> None:
    jpeg = encode(photo(200, 200), "JPEG")
    png = encode(photo(200, 200), "PNG")
    for data in (jpeg[: len(jpeg) // 2], png[: len(png) // 2], jpeg[:3], b"\x89PNG\r\n\x1a\nxx"):
        with pytest.raises(CorruptImage):
            store_upload(data, settings)
    assert not list(settings.data_dir.rglob("*.png"))


def test_decompression_bomb_is_rejected(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uploads, "MAX_PIXELS", 1000)
    data = encode(Image.new("RGB", (100, 100)), "PNG")  # 10,000 pixels, tiny file
    with pytest.raises(ImageTooBig):
        store_upload(data, settings)
    assert not list(settings.data_dir.rglob("*.png"))


def test_pillow_bomb_error_is_mapped(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    data = encode(Image.new("RGB", (100, 100)), "PNG")
    with pytest.raises(ImageTooBig):
        store_upload(data, settings)


def test_failed_upload_leaves_no_file(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(uploads.os, "replace", boom)
    with pytest.raises(OSError):
        store_upload(encode(photo(), "PNG"), settings)
    assert list((settings.data_dir / "uploads").iterdir()) == []
