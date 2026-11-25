# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - before/after picture of the best Luna fix on the paper map."""
import json, math
from PIL import Image, ImageDraw, ImageFont
import bots, luna_fix as lf
lay = json.loads(open("out/tua-opus/layout.json").read())
m = bots.Map(lay, 0.75)
rep = json.load(open("out/luna/report.json"))["tua"]
best = min([r for r in rep["rows"] if r.get("who") == "luna" and r.get("valid")], key=lambda r: (r["score"], r["cost"]))
new, _, cost = lf.apply_fix(lay, m, best["fix"])
for k in ("spawn_b", "objective"):
    o = next(q for q in lay["markers"] if q["kind"] == k); n_ = next(q for q in new["markers"] if q["kind"] == k)
    a, b = lf.to_m(m, o["x"], o["y"]), lf.to_m(m, n_["x"], n_["y"])
    print(k, a, "->", b, f"{math.dist(a, b):.1f} m")
m2 = bots.Map(new, 0.75)
print("static paths before", m.static_path_m, "after", m2.static_path_m)
imgs = []
for title, mm in (("before (your sketch)", m), ("after: B and X moved, walls untouched", m2)):
    im = bots.draw_base(mm, 6).convert("RGB"); d = ImageDraw.Draw(im); sc = im.size[0] / mm.cols
    a, b = mm.spawn["A"], mm.spawn["B"]
    if mm.los(a, b):
        d.line([a[1] * sc, a[0] * sc, b[1] * sc, b[0] * sc], fill=(255, 0, 0), width=3)
    for lbl, c, col in (("A", mm.spawn["A"], (40, 90, 255)), ("B", mm.spawn["B"], (230, 30, 30)), ("X", mm.x, (200, 150, 0))):
        y, x = c[0] * sc, c[1] * sc; d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=col)
        d.text((x - 5, y - 9), lbl, fill="white", font=ImageFont.load_default(size=16))
    canvas = Image.new("RGB", (im.width, im.height + 34), "white"); canvas.paste(im, (0, 34))
    ImageDraw.Draw(canvas).text((10, 8), title, fill="black", font=ImageFont.load_default(size=20)); imgs.append(canvas)
out = Image.new("RGB", (imgs[0].width * 2 + 20, imgs[0].height), "white")
out.paste(imgs[0], (0, 0)); out.paste(imgs[1], (imgs[0].width + 20, 0))
out.save("out/luna/tua_before_after.png"); print("saved")
