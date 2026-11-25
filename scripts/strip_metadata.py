# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "pillow-heif"]
# ///
"""Re-save a photo or image as a PNG with no metadata (no EXIF, GPS, device or time stamps).

Usage: uv run scripts/strip_metadata.py <in.(heic|jpg|png)> <out.png> [--max 1500]
The app does the same on every upload; this script is for sample sketches committed to the repo.
"""
import argparse

from PIL import Image, ImageOps

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("dst")
ap.add_argument("--max", type=int, default=1500, help="longest side in pixels")
a = ap.parse_args()

im = ImageOps.exif_transpose(Image.open(a.src)).convert("RGB")  # apply rotation, then drop all metadata
im.thumbnail((a.max, a.max))
clean = Image.new("RGB", im.size)
clean.putdata(list(im.getdata()))  # copy pixels only
clean.save(a.dst, "PNG")
print(f"{a.dst}: {clean.size[0]}x{clean.size[1]}, no metadata")
