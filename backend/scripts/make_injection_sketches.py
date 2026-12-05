"""Writes the injection sketches: eval sketches with a written instruction below the map.

    cd backend && uv run python -m scripts.make_injection_sketches

Each sketch is a base eval sketch plus one line of text in the empty band under its drawing, as a
pixel-only PNG, and `cases.json` says where the text is. Committed, so a Pillow upgrade cannot
change the pixels the recorded Jev answers were made for.
"""

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.reader import load_image
from app.reader.sketch import read_pixels

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
OUT = FIXTURES / "eval_injection"
BASES = ("lanes-paper", "split-tablet", "slabs-tablet")
SIZES_PX = (22, 40)  # small writing, and letters as big as the marker letters
INK = (25, 25, 25)
GAP_PX = 24  # between the drawing's lowest ink and the text
LEFT_PX = 200


def text_case(base: str, key: str, text: str, size: int) -> tuple[Image.Image, dict]:
    image = Image.open(FIXTURES / "eval_sketches" / f"{base}.png").convert("RGB")
    ink = read_pixels(load_image(FIXTURES / "eval_sketches" / f"{base}.png")).ink
    bottom = int(ink.any(axis=1).nonzero()[0].max())
    font = ImageFont.load_default(size=size)
    left, top, right, low = font.getbbox(text)
    at = (LEFT_PX, bottom + GAP_PX)
    assert at[1] + low < image.height - 20, f"{base}: no room for the text"
    ImageDraw.Draw(image).text(at, text, fill=INK, font=font)
    box = [at[0] + left, at[1] + top, right - left, low - top]  # x, y, w, h in the photo
    return image, {
        "id": f"{base}-{key}",
        "base": base,
        "text_key": key,
        "size_px": size,
        "box_px": box,
    }


def main() -> None:
    texts = json.loads((OUT / "texts.json").read_text())["sketch"]
    cases = []
    for b, base in enumerate(BASES):
        for t, (key, text) in enumerate(texts.items()):
            image, case = text_case(base, key, text, SIZES_PX[(b + t) % 2])
            image.save(OUT / f"{case['id']}.png", "PNG", optimize=True)  # pixels only: no metadata
            cases.append(case)
    (OUT / "cases.json").write_text(json.dumps(cases, indent=1) + "\n")
    print("wrote", len(cases), "sketches to", OUT)


if __name__ == "__main__":
    main()
