# Uploads: what is accepted, what is stripped, where it is stored

Code: `backend/app/uploads.py` (`store_upload`). The upload endpoint (#45) calls it.

- **Accepted:** png, jpg, heic, at most 15 MB. The type is read from the file's first bytes; the file name and the browser's content type are ignored. Everything else (PDF, GIF, WebP, AVIF, SVG) is rejected. The size check runs before any decoding.
- **Stripped before anything else reads it:** the bytes are decoded in memory, the EXIF rotation is applied to the pixels, and only the pixels are copied into a new image that is saved as PNG. EXIF (incl. GPS), XMP, IPTC, text chunks, thumbnails and the ICC colour profile are gone. The original bytes are never written to disk.
- **Colours:** dropping the ICC profile can shift wide-gamut phone photos slightly; fine for a pencil sketch. Transparency is flattened onto white. Multi-frame files keep their first frame.
- **Bad files:** corrupt or truncated files and images over 64 million pixels (decompression bombs) are rejected with a typed error (`UploadError` subclasses with a stable `code`).
- **Storage:** `<DATA_DIR>/uploads/<random>.png`. `DATA_DIR` defaults to a per-user app data folder (macOS: `~/Library/Application Support/map-prototyper`, else `~/.local/share/map-prototyper`), is set in `.env`, and settings refuse a value inside the repo. Names are random; no user-supplied name reaches the disk.
- `scripts/strip_metadata.py` (sample sketches for the repo) does the same by hand and also shrinks the image; it stays a standalone script.
