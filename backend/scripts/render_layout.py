"""Draws a layout top-down as a PNG: walls, low and full cover, spawns A and B, and X.

cd backend && uv run python -m scripts.render_layout <layout.json> <out.png> [title]
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PX = 9  # pixels per metre; a small map (40 m or less) is drawn three times larger
PAD = 30
TITLE_H = 28
MARKERS = (("spawn_a", (30, 90, 220), "A"), ("spawn_b", (210, 40, 40), "B"))
MARKERS += (("objective", (20, 150, 60), "X"),)


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("/System/Library/Fonts/Supplemental/Arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def render(layout: dict, out: Path, title: str) -> None:
    w, h = layout["size_m"]
    scale = PX if max(w, h) > 40 else PX * 3
    im = Image.new("RGB", (int(w * scale) + 2 * PAD, int(h * scale) + 2 * PAD + TITLE_H), "white")
    d = ImageDraw.Draw(im)

    def p(q: list[float]) -> tuple[float, float]:
        return (PAD + q[0] * scale, PAD + TITLE_H + q[1] * scale)

    d.text((PAD, 8), title, fill="black", font=font(16))
    d.rectangle([p([0, 0]), p([w, h])], outline=(220, 220, 220))
    for c in layout["covers"]:
        fill = (90, 90, 90) if c["height"] == "full" else (190, 190, 190)
        d.polygon([p(q) for q in c["points"]], fill=fill, outline="black")
    for wall in layout["walls"]:
        d.line([p(wall["a"]), p(wall["b"])], fill="black", width=max(3, int(0.4 * scale)))
    r = 0.9 * scale
    label = font(max(12, int(1.2 * scale)))
    for key, colour, letter in MARKERS:
        x, y = p(layout["markers"][key])
        d.ellipse([x - r, y - r, x + r, y + r], fill=colour)
        d.text((x + r + 2, y - r - 2), letter, fill=colour, font=label)
    note = f"{w:g} x {h:g} m, low cover light grey, full cover dark grey"
    d.text((PAD, im.height - PAD + 6), note, fill=(110, 110, 110), font=font(11))
    im.save(out, optimize=True)


def main(argv: list[str]) -> None:
    src, out = Path(argv[0]), Path(argv[1])
    title = argv[2] if len(argv) > 2 else src.name.removesuffix(".layout.json")
    render(json.loads(src.read_text()), out, title)


if __name__ == "__main__":
    main(sys.argv[1:])
