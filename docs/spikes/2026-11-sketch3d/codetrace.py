# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif", "opencv-python-headless", "scikit-image"]
# ///
"""THROWAWAY SPIKE - read the sketch with plain code (no model) and compare with the Opus trace.

ink mask (thresholding) -> connected parts -> closed shapes = blocks, small parts = marker candidates,
everything else -> skeleton -> straight segments (Douglas-Peucker) = walls.

Usage:  uv run codetrace.py sketches/<file> [--compare out/<name>-opus] [--ask-model]
Output: out/<name>-code/  (layout.json, overlay.png, report.json)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from skimage.morphology import skeletonize

import spike  # reuse load_image, ink_mask, score, overlay, checks

ROOT = Path(__file__).parent
U = spike.U


def components(mask: np.ndarray):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return [(lab == i, stats[i]) for i in range(1, n)]


def norm(x, y, w, h):
    return round(x / (w - 1) * U, 1), round(y / (h - 1) * U, 1)


def trace_paths(skel: np.ndarray) -> list[list[tuple[int, int]]]:
    """Walk the 1-px skeleton from node to node (nodes = ends and junctions); loops are walked too."""
    ys, xs = np.nonzero(skel)
    pix = set(zip(ys.tolist(), xs.tolist()))
    nb = lambda p: [(p[0] + dy, p[1] + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy or dx) and (p[0] + dy, p[1] + dx) in pix]
    deg = {p: len(nb(p)) for p in pix}
    nodes = {p for p, d in deg.items() if d != 2}
    used, paths = set(), []

    def walk(a, b):
        path, prev, cur = [a, b], a, b
        while cur not in nodes:
            nxt = [q for q in nb(cur) if q != prev and frozenset((cur, q)) not in used]
            if not nxt:
                break
            used.add(frozenset((cur, nxt[0])))
            prev, cur = cur, nxt[0]
            path.append(cur)
            if cur == a:
                break
        return path

    for a in list(nodes) + list(pix):  # second pass catches pure loops
        for b in nb(a):
            e = frozenset((a, b))
            if e in used:
                continue
            used.add(e)
            paths.append(walk(a, b))
    return paths


def code_trace(im: Image.Image, classifier=None) -> tuple[dict, np.ndarray, dict]:
    t0 = time.time()
    ink = spike.ink_mask(im)
    h, w = ink.shape
    gap = max(3, w // 200)  # close small pen gaps; real door gaps are wider
    closed = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((gap, gap), np.uint8)) > 0
    walls, blocks, markers, dropped, meta_calls = [], [], [], 0, []
    eps = max(2.0, w / 160)  # Douglas-Peucker tolerance: how wobbly a line may be and still count as straight
    for comp, (x, y, bw, bh, area) in components(closed):
        if x <= 1 or y <= 1 or x + bw >= w - 2 or y + bh >= h - 2:  # touches the photo edge: desk, paper edge
            dropped += 1
            continue
        size = max(bw, bh) / w
        cnts, hier = cv2.findContours(comp.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        holes = [c for c, hh in zip(cnts, hier[0]) if hh[3] != -1]
        hole_area = sum(cv2.contourArea(c) for c in holes)
        big_hole = max((cv2.contourArea(c) for c in holes), default=0)
        if classifier and size < 0.1:
            # hybrid: only small parts are unclear (letter or small shape?); a small model sees just that crop
            pad = max(bw, bh) // 2
            crop = im.crop((x - pad, y - pad, x + bw + pad, y + bh + pad))
            crop = crop.resize((160, round(160 * crop.height / crop.width)), Image.LANCZOS)
            t = classifier(crop)
            meta_calls.append(t)
            if t in ("A", "B", "X"):
                cx, cy = norm(x + bw / 2, y + bh / 2, w, h)
                kind = {"A": "spawn_a", "B": "spawn_b", "X": "objective"}[t]
                markers.append({"kind": kind, "text": t, "x": cx, "y": cy, "r": round(max(bw, bh) / 2 / w * U, 1)})
                continue
        elif size < 0.06 and big_hole < 0.35 * bw * bh:
            # small part without a roomy inside: a letter or symbol, not geometry
            cx, cy = norm(x + bw / 2, y + bh / 2, w, h)
            markers.append({"kind": "other", "text": "?", "x": cx, "y": cy, "r": round(max(bw, bh) / 2 / w * U, 1), })
            continue
        if size < 0.25 and big_hole > 0.3 * bw * bh:
            # closed shape on its own: cover block; the outline is the hole's border
            c = max(holes, key=cv2.contourArea)
            poly = cv2.approxPolyDP(c, eps, True)[:, 0, :]
            blocks.append({"points": [list(norm(px, py, w, h)) for px, py in poly], "height": "low" if size < 0.09 else "full"})
            comp = comp & ~cv2.dilate(cv2.drawContours(np.zeros((h, w), np.uint8), [c], -1, 1, gap * 3), np.ones((3, 3), np.uint8)).astype(bool)
            if comp.sum() < gap * 20:
                continue
        skel = skeletonize(comp)
        for path in trace_paths(skel):
            if len(path) < gap * 3:  # spur from skeletonising a thick stroke
                continue
            pts = np.array([[p[1], p[0]] for p in path], np.int32).reshape(-1, 1, 2)
            poly = cv2.approxPolyDP(pts, eps, False)[:, 0, :]
            for (x1, y1), (x2, y2) in zip(poly[:-1], poly[1:]):
                a, b = norm(x1, y1, w, h), norm(x2, y2, w, h)
                walls.append({"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]})
    layout = {"walls": walls, "blocks": blocks, "markers": markers, "map_width_m": 80, "notes": "code trace"}
    return layout, ink, {"seconds": round(time.time() - t0, 2), "dropped_edge_parts": dropped, "model_calls": meta_calls}


def classify(crop: Image.Image) -> str:
    import base64, io
    buf = io.BytesIO()
    crop.convert("RGB").save(buf, "PNG")
    msg = {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}},
        {"type": "text", "text": "This is a small crop from a hand-drawn map. Map makers mark spawns with the letters A and B and the objective with X. Is this crop the letter A, the letter B, the letter X, or a shape/line? Answer with exactly one word: A, B, X or other."}]}}
    p = subprocess.run(["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                        "--tools", "", "--no-session-persistence", "--model", "haiku"],
                       input=json.dumps(msg) + "\n", capture_output=True, text=True, timeout=120)
    for line in p.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "result":
            t = (ev.get("result") or "").strip().upper()
            return next((c for c in ("A", "B", "X") if t.startswith(c)), "other")
    return "other"


def map_box(layout: dict, im_size) -> tuple[int, int, int, int]:
    """Pixel box around the drawn map (walls + blocks), used to score 'inside the map' only."""
    w, h = im_size
    xs = [v for s in layout["walls"] for v in (s["x1"], s["x2"])] + [p[0] for b in layout["blocks"] for p in b["points"]]
    ys = [v for s in layout["walls"] for v in (s["y1"], s["y2"])] + [p[1] for b in layout["blocks"] for p in b["points"]]
    pad = 0.02 * U
    to = lambda v, n: int(np.clip((v / U) * (n - 1), 0, n - 1))
    return to(min(xs) - pad, w), to(min(ys) - pad, h), to(max(xs) + pad, w), to(max(ys) + pad, h)


def inside_score(layout: dict, ink: np.ndarray, box) -> dict:
    x0, y0, x1, y1 = box
    m = np.zeros_like(ink)
    m[y0:y1, x0:x1] = True
    return spike.score(layout, ink & m)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sketch", type=Path)
    ap.add_argument("--compare", type=Path, help="folder with an earlier model trace (layout.json)")
    ap.add_argument("--ask-model", action="store_true", help="send only small unclear parts (letter or shape?) to Haiku via the subscription")
    a = ap.parse_args()
    im = spike.load_image(a.sketch)
    out = ROOT / "out" / f"{a.sketch.stem}-code"
    out.mkdir(parents=True, exist_ok=True)
    layout, ink, meta = code_trace(im, classify if a.ask_model else None)
    sc, ok, ex, mi = spike.score(layout, ink)
    spike.overlay(im, layout, ok, ex, mi).save(out / "overlay.png")
    box = map_box(layout, im.size)
    rep = {"code": {**meta, **sc, "inside_map": inside_score(layout, ink, box),
                    "walls": len(layout["walls"]), "blocks": len(layout["blocks"]),
                    "markers": [m["text"] for m in layout["markers"]]}}
    kinds = {m["kind"] for m in layout["markers"]}
    if {"spawn_a", "spawn_b", "objective"} <= kinds:
        rep["code"]["checks"] = spike.checks(layout, im.size[1] / im.size[0])
    if a.compare:
        ref = json.loads((a.compare / "layout.json").read_text())
        rep["model"] = {**spike.score(ref, ink)[0], "inside_map": inside_score(ref, ink, box),
                        "walls": len(ref["walls"]), "blocks": len(ref["blocks"]),
                        "markers": [m["text"] for m in ref["markers"]],
                        "checks": json.loads((a.compare / "report.json").read_text()).get("checks")}
    (out / "layout.json").write_text(json.dumps(layout, indent=1))
    (out / "report.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
