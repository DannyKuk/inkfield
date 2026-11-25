# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif", "opencv-python-headless", "scikit-image"]
# ///
"""THROWAWAY SPIKE - cut out the small unclear parts (letters or shapes) of both sketches, no model."""
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw
import spike, codetrace
OUT = Path(__file__).parent / "out" / "jev"; OUT.mkdir(parents=True, exist_ok=True)
index = []
for sk in ("map.png", "tua.HEIC"):
    im = spike.load_image(Path("sketches") / sk)
    ink = spike.ink_mask(im); h, w = ink.shape
    gap = max(3, w // 200)
    closed = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((gap, gap), np.uint8)) > 0
    for comp, (x, y, bw, bh, area) in codetrace.components(closed):
        if x <= 1 or y <= 1 or x + bw >= w - 2 or y + bh >= h - 2 or max(bw, bh) / w >= 0.1:
            continue
        pad = max(bw, bh) // 2
        crop = im.crop((x - pad, y - pad, x + bw + pad, y + bh + pad))
        crop = crop.resize((160, round(160 * crop.height / crop.width)), Image.LANCZOS)
        name = f"{Path(sk).stem}_{len([i for i in index if i['sketch'] == sk]):02d}"
        crop.save(OUT / f"{name}.png"); index.append({"sketch": sk, "name": name, "box": [int(x), int(y), int(bw), int(bh)]})
(OUT / "crops.json").write_text(json.dumps(index, indent=1))
tiles = [Image.open(OUT / f"{i['name']}.png").convert("RGB") for i in index]
cols = 7; tw = 170; th = 190
sheet = Image.new("RGB", (cols * tw, ((len(tiles) + cols - 1) // cols) * th), "white"); d = ImageDraw.Draw(sheet)
for k, (t, i) in enumerate(zip(tiles, index)):
    t.thumbnail((160, 160)); X, Y = (k % cols) * tw, (k // cols) * th
    sheet.paste(t, (X + 5, Y + 5)); d.text((X + 5, Y + 170), f"{k}: {i['name']}", fill="black")
sheet.save(OUT / "crops_sheet.png"); print(len(index), "crops")
