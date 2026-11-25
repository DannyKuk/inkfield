# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - spawns in opposite corners, X where both teams walk the same distance. Pure code, no model.

Compares: your sketch as drawn, Luna's best fix, and the two diagonal-corner setups.
Output: out/diag/ (compare.png, results.json)
"""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import bots
import luna_fix as lf

ROOT = Path(__file__).parent
OUT = ROOT / "out" / "diag"
ASPECT = 0.75


def clear_cells(m: bots.Map, reach: np.ndarray, r: int = 4) -> np.ndarray:
    """Open floor with ~2 m free around it (a spawn or X needs room), reachable from the rest of the map."""
    ok = np.zeros_like(m.move)
    for y in range(r, m.rows - r):
        for x in range(r, m.cols - r):
            ok[y, x] = reach[y, x] and not m.move[y - r:y + r + 1, x - r:x + r + 1].any()
    return ok


def to_marker(m, c, kind):
    y, x = c
    return {"kind": kind, "text": {"spawn_a": "A", "spawn_b": "B", "objective": "X"}[kind],
            "x": round(x / (m.cols - 1) * 1000, 1), "y": round(y / (m.rows - 1) * 1000, 1), "r": 15}


def setup(lay, m, ok, a, b):
    """Place X where both walks are (nearly) equal, as central as possible; return the new layout."""
    ones = np.ones((m.rows, m.cols))
    fa, fb = m.field(a, ones), m.field(b, ones)
    cy, cx = np.argwhere(ok).mean(0)
    cand = np.argwhere(ok & (np.abs(fa - fb) * bots.CELL <= 1.0) & (fa * bots.CELL >= 12) & (fb * bots.CELL >= 12))
    x = tuple(min(cand, key=lambda c: math.hypot(c[0] - cy, c[1] - cx)))
    L = json.loads(json.dumps(lay))
    L["markers"] = [to_marker(m, a, "spawn_a"), to_marker(m, b, "spawn_b"), to_marker(m, x, "objective")]
    return L


def change_cost(m, old, new):
    cost = 0.0
    for k, base in (("spawn_a", 1), ("spawn_b", 1), ("objective", 2)):
        o = next(q for q in old["markers"] if q["kind"] == k)
        n = next(q for q in new["markers"] if q["kind"] == k)
        d = math.dist(lf.to_m(m, o["x"], o["y"]), lf.to_m(m, n["x"], n["y"]))
        if d > 0.5:
            cost += base + d / 10
    return round(cost, 1)


def picture(title, mm, sub):
    im = bots.draw_base(mm, 6).convert("RGB")
    d = ImageDraw.Draw(im)
    sc = im.size[0] / mm.cols
    a, b = mm.spawn["A"], mm.spawn["B"]
    if mm.los(a, b):
        d.line([a[1] * sc, a[0] * sc, b[1] * sc, b[0] * sc], fill=(255, 0, 0), width=3)
    for lbl, c, col in (("A", a, (40, 90, 255)), ("B", b, (230, 30, 30)), ("X", mm.x, (200, 150, 0))):
        y, x = c[0] * sc, c[1] * sc
        d.ellipse([x - 13, y - 13, x + 13, y + 13], fill=col)
        d.text((x - 5, y - 9), lbl, fill="white", font=ImageFont.load_default(size=16))
    c = Image.new("RGB", (im.width, im.height + 56), "white")
    c.paste(im, (0, 56))
    dd = ImageDraw.Draw(c)
    dd.text((8, 6), title, fill="black", font=ImageFont.load_default(size=18))
    dd.text((8, 30), sub, fill=(70, 70, 70), font=ImageFont.load_default(size=14))
    return c


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tua = json.loads((ROOT / "out/tua-opus/layout.json").read_text())
    m = bots.Map(tua, ASPECT)
    reach = np.isfinite(m.field(m.x, np.ones((m.rows, m.cols))))
    ok = clear_cells(m, reach)
    ys, xs = np.nonzero(ok)
    corners = {"top-left": (ys.min(), xs.min()), "top-right": (ys.min(), xs.max()),
               "bottom-left": (ys.max(), xs.min()), "bottom-right": (ys.max(), xs.max())}
    spot = {k: tuple(min(np.argwhere(ok), key=lambda c: math.hypot(c[0] - cy, c[1] - cx))) for k, (cy, cx) in corners.items()}

    rep = json.load(open(ROOT / "out/luna/report.json"))["tua"]
    best = min([r for r in rep["rows"] if r.get("who") == "luna" and r.get("valid")], key=lambda r: (r["score"], r["cost"]))
    luna, _, _ = lf.apply_fix(tua, m, best["fix"])
    setups = [("your sketch, as drawn", tua), ("Luna's best fix", luna),
              ("A bottom-left, B top-right", setup(tua, m, ok, spot["bottom-left"], spot["top-right"])),
              ("A top-left, B bottom-right", setup(tua, m, ok, spot["top-left"], spot["bottom-right"]))]
    rows, pics = [], []
    for name, lay in setups:
        r = bots.run(name, lay, ASPECT, 800)
        rs = bots.run(name + " swapped", bots.swap(lay), ASPECT, 800)
        mm = r["_map"]
        sa, sb = lf.to_m(mm, *[next(q for q in lay["markers"] if q["kind"] == "spawn_a")[k] for k in ("x", "y")]), \
            lf.to_m(mm, *[next(q for q in lay["markers"] if q["kind"] == "spawn_b")[k] for k in ("x", "y")])
        row = {"setup": name, "A_win": r["A_win_pct"], "A_win_swapped_sides": round(100 - rs["A_win_pct"], 1),
               "spawns_see_each_other": bool(mm.los(mm.spawn["A"], mm.spawn["B"])), "kills_near_X": r["kills_near_X_pct"],
               "round_s": r["avg_round_s"], "first_contact_s": r["first_contact_s"],
               "walk_to_X_A_m": mm.static_path_m["A"], "walk_to_X_B_m": mm.static_path_m["B"],
               "spawn_distance_m": round(math.dist(sa, sb), 1), "change_cost": change_cost(m, tua, lay)}
        rows.append(row)
        print(json.dumps(row))
        pics.append(picture(name, mm, f"A wins {row['A_win']}% (sides swapped: {row['A_win_swapped_sides']}%) | near X {row['kills_near_X']}% "
                                      f"| walk {row['walk_to_X_A_m']}/{row['walk_to_X_B_m']} m | cost {row['change_cost']}"))
    w, h = pics[0].size
    sheet = Image.new("RGB", (w * 2 + 20, h * 2 + 20), "white")
    for i, p in enumerate(pics):
        sheet.paste(p, ((i % 2) * (w + 20), (i // 2) * (h + 20)))
    sheet.save(OUT / "compare.png")
    (OUT / "results.json").write_text(json.dumps(rows, indent=1))
    print(OUT / "compare.png")


if __name__ == "__main__":
    main()
