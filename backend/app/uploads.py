"""Uploads: accept a photo or image, re-save it as a PNG with no metadata, store it.

The goal is that no photo metadata (GPS, device, time stamps) ever reaches the pipeline or disk.
The raw bytes are only ever held in memory: they are checked, decoded, copied pixel by pixel into
a fresh image and written out as a new PNG. Nothing the client sends (file name, content type)
is trusted or used; the type is detected from the bytes and the stored name is random.

What is dropped: EXIF (incl. GPS), XMP, IPTC, text chunks, thumbnails and the ICC colour profile.
The EXIF rotation is applied to the pixels first, so the sketch is not turned. Dropping the ICC
profile can shift colours slightly on wide-gamut phone photos; a pencil sketch does not need them.
Transparency is flattened onto white. Animated or multi-frame files keep their first frame.
"""

import io
import os
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from app.settings import Settings, get_settings

register_heif_opener()

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 64_000_000  # above 48 MP phone photos, below Pillow's own bomb warning (~89 MP)
UPLOAD_SUBDIR = "uploads"

_HEIF_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs"}
_PIL_FORMAT = {"png": "PNG", "jpeg": "JPEG", "heic": "HEIF"}


class UploadError(Exception):
    """The upload was rejected. `code` is a stable machine-readable reason."""

    code = "rejected"


class FileTooLarge(UploadError):
    code = "too_large"


class UnsupportedType(UploadError):
    code = "unsupported_type"


class CorruptImage(UploadError):
    code = "corrupt_image"


class ImageTooBig(UploadError):
    code = "image_too_big"


@dataclass(frozen=True)
class StoredUpload:
    path: Path
    width: int
    height: int
    source_format: str  # "png", "jpeg" or "heic": what was uploaded, not what is stored


def sniff_format(data: bytes) -> str | None:
    """png / jpeg / heic from the first bytes, or None. Ignores file name and content type."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[4:8] == b"ftyp" and _is_heic(data):
        return "heic"
    return None


def _is_heic(data: bytes) -> bool:
    """HEIC by brand. `mif1` is shared with AVIF, so it counts only with a HEVC brand beside it."""
    major = data[8:12]
    if major in _HEIF_BRANDS:
        return True
    if major != b"mif1":
        return False
    box_size = min(int.from_bytes(data[:4], "big"), 256)
    compatible = {data[i : i + 4] for i in range(16, box_size - 3, 4)}
    return bool(compatible & _HEIF_BRANDS)


def strip_to_pixels(data: bytes, source_format: str) -> Image.Image:
    """Decode `data` and return a new RGB image that holds the pixels only (no info, no EXIF)."""
    try:
        with Image.open(io.BytesIO(data), formats=[_PIL_FORMAT[source_format]]) as opened:
            width, height = opened.size
            if width * height > MAX_PIXELS:  # checked from the header, before decoding pixels
                raise ImageTooBig(f"image has more than {MAX_PIXELS} pixels")
            oriented = ImageOps.exif_transpose(opened)  # rotate the pixels, then metadata goes
            if oriented.mode in ("RGBA", "LA", "PA") or "transparency" in oriented.info:
                rgba = oriented.convert("RGBA")
                rgb = Image.new("RGB", rgba.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb = oriented.convert("RGB")
            return Image.frombytes("RGB", rgb.size, rgb.tobytes())
    except UploadError:
        raise
    except Image.DecompressionBombError as exc:
        raise ImageTooBig("image is too large to decode safely") from exc
    except Exception as exc:  # untrusted bytes: any decoder failure means a corrupt file
        raise CorruptImage("file could not be read as an image") from exc


def store_upload(data: bytes, settings: Settings | None = None) -> StoredUpload:
    """Validate an uploaded image and store it, metadata-free, under `<data_dir>/uploads/`.

    Raises FileTooLarge, UnsupportedType, ImageTooBig or CorruptImage (all UploadError).
    """
    settings = settings or get_settings()
    if len(data) > MAX_UPLOAD_BYTES:  # before any decoding
        raise FileTooLarge(f"file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    source_format = sniff_format(data)
    if source_format is None:
        raise UnsupportedType("only png, jpg and heic images are accepted")

    clean = strip_to_pixels(data, source_format)

    folder = settings.data_dir / UPLOAD_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{secrets.token_hex(16)}.png"
    # Write to a temp file in the same folder, then rename: no half-written upload is ever visible.
    fd, tmp_name = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp:
            clean.save(tmp, "PNG")  # no pnginfo, exif or icc_profile: pixels only
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return StoredUpload(path, clean.width, clean.height, source_format)
