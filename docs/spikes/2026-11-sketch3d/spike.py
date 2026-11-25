# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - sketch -> layout (Claude via your subscription) -> self-check against the ink -> 3D walk.

Usage:  uv run spike.py sketches/my_map.png [--mode shooter|dungeon|building] [--rounds 3] [--model opus]
Output: out/<name>/  (round overlays, layout.json, report.txt, map.html)
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # noqa: BLE001
    pass

ROOT = Path(__file__).parent
U = 1000.0  # normalised coordinate range on both axes

PT = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["walls", "blocks", "markers", "map_width_m", "notes"],
    "properties": {
        "walls": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["x1", "y1", "x2", "y2"],
                "properties": {k: {"type": "number"} for k in ("x1", "y1", "x2", "y2")},
            },
        },
        "blocks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["points", "height"],
                "properties": {
                    "points": {"type": "array", "items": PT, "minItems": 3},
                    "height": {"type": "string", "enum": ["low", "full"]},
                },
            },
        },
        "markers": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "text", "x", "y", "r"],
                "properties": {
                    "kind": {"type": "string", "enum": ["spawn_a", "spawn_b", "objective", "room_label", "other"]},
                    "text": {"type": "string"},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "r": {"type": "number"},
                },
            },
        },
        "map_width_m": {"type": "number"},
        "notes": {"type": "string"},
    },
}

SYSTEM = (
    "You turn images of hand-drawn maps into precise vector layouts. "
    "You are careful about geometry: endpoints go exactly where the drawn lines end. "
    "Answer only through the JSON schema."
)

MODE_HINT = {
    "shooter": "It is a multiplayer shooter map. 'A' and 'B' are team spawns, 'X' is an objective. "
    "Small closed shapes in open areas are usually cover (height 'low' if small, else 'full').",
    "dungeon": "It is a dungeon map: rooms joined by corridors. Words name rooms. 'A' is the start, 'X' is the goal.",
    "building": "It is a building floor plan. Words name rooms. Gaps in walls are doors. Closed shapes are furniture or columns.",
}

CONVENTIONS = """Coordinate system: x from 0 (left edge of the image) to 1000 (right edge); y from 0 (top edge) to 1000 (bottom edge). Both axes are normalised separately to the image size ({w}x{h} px).

How to read the drawing:
- Open drawn lines are WALLS. Give each straight stretch as one segment; split curved or bent lines into several short straight segments that follow the line.
- A gap in a line is an opening (door, passage). Never bridge a gap; end the segment where the ink ends.
- A small closed shape (triangle, box, blob) standing on its own is a solid BLOCK. Give its outline as a polygon (3-12 points, in order). Do not also list its edges as walls.
- The big outline around the whole map is walls, not a block.
- Letters A and B are spawns (spawn_a, spawn_b), X is an objective, other words are room labels. A marker's x,y is the centre of the glyph and r its radius (same units as x). Never turn letters into walls or blocks.
- map_width_m: your estimate of the real width of the map in metres (shooter maps are usually 50-120 m wide, houses 8-20 m).
- notes: one or two sentences on anything ambiguous.
"""


# ---------------------------------------------------------------- claude ----
def claude_call(images: list[Image.Image], text: str, model: str, effort: str) -> tuple[dict, dict]:
    content = []
    for im in images:
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "PNG")
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}})
    content.append({"type": "text", "text": text})
    msg = {"type": "user", "message": {"role": "user", "content": content}}
    cmd = [
        "claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--tools", "", "--no-session-persistence", "--model", model, "--effort", effort,
        "--system-prompt", SYSTEM, "--json-schema", json.dumps(SCHEMA),
    ]
    t0 = time.time()
    p = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True, text=True, timeout=900)
    meta = {"seconds": round(time.time() - t0, 1)}
    result = None
    for line in p.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            meta["auth"] = ev.get("apiKeySource")
        if ev.get("type") == "result":
            result = ev
    if not result or result.get("is_error") or not result.get("structured_output"):
        sys.exit(f"claude call failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    meta["api_equiv_usd"] = round(result.get("total_cost_usd") or 0, 3)
    return result["structured_output"], meta


# ----------------------------------------------------------------- image ----
def load_image(path: Path) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((1500, 1500))
    return im


def otsu(values: np.ndarray) -> float:
    hist, edges = np.histogram(values, bins=256)
    p = hist / hist.sum()
    omega, mu = np.cumsum(p), np.cumsum(p * edges[:-1])
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega))
    if np.all(np.isnan(sb)) or np.ptp(values) < 20:  # clean digital drawing: ink is uniform
        return 25.0
    return float(edges[np.nanargmax(sb)])


def ink_mask(im: Image.Image) -> np.ndarray:
    gray = im.convert("L")
    g = np.asarray(gray, dtype=np.float32)
    bg = np.asarray(gray.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(20)), dtype=np.float32)
    diff = bg - g
    thr = max(25.0, otsu(diff[diff > 5]) if (diff > 5).sum() > 100 else 25.0)
    mask = drop_thick(diff > thr)
    return drop_small(mask, max(8, mask.shape[1] // 150))


def drop_thick(mask: np.ndarray) -> np.ndarray:
    """Pen strokes are thin. Thick dark bands (paper edge against the desk, shadows) are not walls."""
    s = max(5, (mask.shape[1] // 100) | 1)
    im = Image.fromarray(mask.astype(np.uint8) * 255)
    thick = np.asarray(im.filter(ImageFilter.MinFilter(s)).filter(ImageFilter.MaxFilter(s))) > 0
    return mask & ~dilate(thick, s // 2 + 4)


def drop_small(mask: np.ndarray, min_px: int) -> np.ndarray:
    h, w = mask.shape
    seen = np.zeros_like(mask)
    out = mask.copy()
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys, xs):
        if seen[y0, x0]:
            continue
        comp, q = [], deque([(y0, x0)])
        seen[y0, x0] = True
        while q:
            y, x = q.popleft()
            comp.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        q.append((ny, nx))
        if len(comp) < min_px:
            for y, x in comp:
                out[y, x] = False
    return out


def dilate(mask: np.ndarray, px: int) -> np.ndarray:
    k = px * 2 + 1
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(k))) > 0


def to_px(x, y, w, h):
    return x / U * (w - 1), y / U * (h - 1)


def raster_layout(layout: dict, w: int, h: int, width_px: int) -> np.ndarray:
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    for s in layout["walls"]:
        d.line([to_px(s["x1"], s["y1"], w, h), to_px(s["x2"], s["y2"], w, h)], fill=255, width=width_px)
    for b in layout["blocks"]:
        pts = [to_px(x, y, w, h) for x, y in b["points"]]
        d.line(pts + [pts[0]], fill=255, width=width_px)
    return np.asarray(im) > 0


def marker_mask(layout: dict, w: int, h: int, grow: float = 1.4) -> np.ndarray:
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    for m in layout["markers"]:
        cx, cy = to_px(m["x"], m["y"], w, h)
        r = max(m["r"], 8) / U * w * grow
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    return np.asarray(im) > 0


def score(layout: dict, ink: np.ndarray) -> tuple[dict, np.ndarray, np.ndarray, np.ndarray]:
    h, w = ink.shape
    tol = max(3, round(max(w, h) / 120))
    model = raster_layout(layout, w, h, 3)
    ink_nm = ink & ~marker_mask(layout, w, h)
    model_ok = model & dilate(ink_nm, tol)
    ink_hit = ink_nm & dilate(model, tol)
    prec = model_ok.sum() / max(1, model.sum())
    rec = ink_hit.sum() / max(1, ink_nm.sum())
    f1 = 2 * prec * rec / max(1e-9, prec + rec)
    missed = ink_nm & ~ink_hit
    extra = model & ~model_ok
    return {"precision": round(float(prec), 3), "recall": round(float(rec), 3), "f1": round(float(f1), 3)}, model_ok, extra, missed


def overlay(im: Image.Image, layout: dict, ok, extra, missed) -> Image.Image:
    w, h = im.size
    base = Image.blend(im.convert("RGB"), Image.new("RGB", im.size, "white"), 0.65)
    arr = np.asarray(base).copy()
    arr[dilate(missed, 1)] = (40, 90, 255)
    arr[dilate(ok, 1)] = (20, 170, 60)
    arr[dilate(extra, 1)] = (255, 130, 0)
    out = Image.fromarray(arr)
    d = ImageDraw.Draw(out)
    font = ImageFont.load_default(size=max(11, w // 90))
    for i in range(0, 1001, 100):
        x, _ = to_px(i, 0, w, h)
        _, y = to_px(0, i, w, h)
        d.line([(x, 0), (x, h)], fill=(200, 200, 200), width=1)
        d.line([(0, y), (w, y)], fill=(200, 200, 200), width=1)
        d.text((x + 2, 2), str(i), fill=(120, 120, 120), font=font)
        d.text((2, y + 2), str(i), fill=(120, 120, 120), font=font)
    for m in layout["markers"]:
        cx, cy = to_px(m["x"], m["y"], w, h)
        r = max(m["r"], 8) / U * w
        col = {"spawn_a": (0, 90, 255), "spawn_b": (230, 30, 30), "objective": (200, 150, 0)}.get(m["kind"], (140, 0, 160))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=3)
        d.text((cx + r + 3, cy - r), f'{m["kind"]}:{m["text"]}', fill=col, font=font)
    return out


# ---------------------------------------------------------------- checks ----
def walk_grid(layout: dict, cols: int, rows: int, cell_m: float) -> np.ndarray:
    """True = wall. Walls get 0.4 m thickness plus 0.35 m player radius."""
    scale = 4
    im = Image.new("L", (cols * scale, rows * scale), 0)
    d = ImageDraw.Draw(im)
    pad_px = max(1, round((0.2 + 0.35) / cell_m * scale))
    W, H = cols * scale, rows * scale
    for s in layout["walls"]:
        d.line([to_px(s["x1"], s["y1"], W, H), to_px(s["x2"], s["y2"], W, H)], fill=255, width=2 * pad_px)
    for b in layout["blocks"]:
        pts = [to_px(x, y, W, H) for x, y in b["points"]]
        d.polygon(pts, fill=255)
        d.line(pts + [pts[0]], fill=255, width=2 * pad_px)
    small = im.resize((cols, rows), Image.Resampling.BOX)
    return np.asarray(small) > 40


def bfs(grid: np.ndarray, start, goal) -> float | None:
    rows, cols = grid.shape
    dist = np.full(grid.shape, -1.0)
    sy, sx = start
    gy, gx = goal
    if grid[sy, sx] or grid[gy, gx]:
        grid = grid.copy()
        grid[sy, sx] = grid[gy, gx] = False
    dist[sy, sx] = 0
    q = deque([(sy, sx)])
    steps = [(-1, 0, 1), (1, 0, 1), (0, -1, 1), (0, 1, 1), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]
    # Dijkstra-lite: grid small, use simple relaxation queue
    while q:
        y, x = q.popleft()
        for dy, dx, c in steps:
            ny, nx = y + dy, x + dx
            if 0 <= ny < rows and 0 <= nx < cols and not grid[ny, nx]:
                if dy and dx and (grid[y, nx] or grid[ny, x]):
                    continue
                nd = dist[y, x] + c
                if dist[ny, nx] < 0 or nd < dist[ny, nx] - 1e-6:
                    dist[ny, nx] = nd
                    q.append((ny, nx))
    return None if dist[gy, gx] < 0 else float(dist[gy, gx])


def line_of_sight(grid: np.ndarray, a, b) -> bool:
    (y0, x0), (y1, x1) = a, b
    n = int(max(abs(y1 - y0), abs(x1 - x0))) + 1
    for t in np.linspace(0, 1, n):
        y, x = round(y0 + (y1 - y0) * t), round(x0 + (x1 - x0) * t)
        if grid[y, x]:
            return False
    return True


def checks(layout: dict, aspect: float) -> dict:
    width_m = float(layout["map_width_m"]) or 60.0
    depth_m = width_m * aspect
    cell_m = 0.5
    cols, rows = max(20, round(width_m / cell_m)), max(20, round(depth_m / cell_m))
    grid = walk_grid(layout, cols, rows, cell_m)

    def cell(m):
        return min(rows - 1, int(m["y"] / U * rows)), min(cols - 1, int(m["x"] / U * cols))

    mk = {k: [m for m in layout["markers"] if m["kind"] == k] for k in ("spawn_a", "spawn_b", "objective")}
    out: dict = {"cell_m": cell_m, "paths": []}
    for obj in mk["objective"]:
        row = {"objective": obj["text"] or "X"}
        for k in ("spawn_a", "spawn_b"):
            if mk[k]:
                d = bfs(grid, cell(mk[k][0]), cell(obj))
                row[k] = None if d is None else round(d * cell_m, 1)
        a, b = row.get("spawn_a"), row.get("spawn_b")
        if a and b:
            row["imbalance_pct"] = round(abs(a - b) / max(a, b) * 100, 1)
        out["paths"].append(row)
    if mk["spawn_a"] and mk["spawn_b"]:
        out["spawns_see_each_other"] = line_of_sight(grid, cell(mk["spawn_a"][0]), cell(mk["spawn_b"][0]))
        d = bfs(grid, cell(mk["spawn_a"][0]), cell(mk["spawn_b"][0]))
        out["spawn_to_spawn_m"] = None if d is None else round(d * cell_m, 1)
    return out


# ---------------------------------------------------------------- viewer ----
def write_viewer(path: Path, im: Image.Image, layout: dict, report: dict) -> None:
    w, h = im.size
    width_m = float(layout["map_width_m"]) or 60.0
    depth_m = width_m * h / w
    sx, sz = width_m / U, depth_m / U
    data = {
        "width_m": width_m,
        "depth_m": depth_m,
        "walls": [[s["x1"] * sx, s["y1"] * sz, s["x2"] * sx, s["y2"] * sz] for s in layout["walls"]],
        "blocks": [{"pts": [[x * sx, y * sz] for x, y in b["points"]], "h": 1.1 if b["height"] == "low" else 3.0} for b in layout["blocks"]],
        "markers": [{"kind": m["kind"], "text": m["text"], "x": m["x"] * sx, "z": m["y"] * sz} for m in layout["markers"]],
        "report": report,
    }
    thumb = im.copy()
    thumb.thumbnail((1400, 1400))
    buf = io.BytesIO()
    thumb.convert("RGB").save(buf, "JPEG", quality=75)
    floor = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    html = (ROOT / "viewer.html").read_text()
    path.write_text(html.replace("__DATA__", json.dumps(data)).replace("__FLOOR__", floor))


# ------------------------------------------------------------------ main ----
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("sketch", type=Path)
    ap.add_argument("--mode", default="shooter", choices=list(MODE_HINT))
    ap.add_argument("--rounds", type=int, default=3, help="max self-check fix rounds after the first read")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args()

    im = load_image(args.sketch)
    w, h = im.size
    out = ROOT / "out" / f"{args.sketch.stem}-{args.model}"
    out.mkdir(parents=True, exist_ok=True)
    ink = ink_mask(im)
    Image.fromarray(ink.astype(np.uint8) * 255).save(out / "ink.png")

    conv = CONVENTIONS.format(w=w, h=h)
    log = []
    print(f"[read] {args.sketch.name} {w}x{h}, mode={args.mode}, model={args.model}")
    layout, meta = claude_call([im], f"{MODE_HINT[args.mode]}\n\n{conv}\nTrace this drawing into the layout.", args.model, args.effort)
    best = None
    for rnd in range(args.rounds + 1):
        sc, ok, extra, missed = score(layout, ink)
        ov = overlay(im, layout, ok, extra, missed)
        ov.save(out / f"round{rnd}.png")
        (out / f"round{rnd}.json").write_text(json.dumps(layout, indent=1))
        entry = {"round": rnd, **sc, "walls": len(layout["walls"]), "blocks": len(layout["blocks"]), "markers": len(layout["markers"]), **meta}
        log.append(entry)
        print(f"[round {rnd}] f1={sc['f1']} precision={sc['precision']} recall={sc['recall']} "
              f"walls={entry['walls']} blocks={entry['blocks']} ({meta['seconds']}s, auth={meta.get('auth')}, api-equiv ${meta['api_equiv_usd']})")
        if best is None or sc["f1"] > best[1]["f1"]:
            best = (layout, sc, rnd)
        if rnd == args.rounds or sc["f1"] >= 0.97:
            break
        if rnd > 0 and sc["f1"] < log[-2]["f1"] + 0.005:
            print("[stop] no further improvement")
            break
        fix = (
            f"{MODE_HINT[args.mode]}\n\n{conv}\n"
            "Image 1 is the original drawing. Image 2 is YOUR current layout drawn over a faded copy, with a labelled grid in the same 0-1000 units.\n"
            "GREEN = your lines that sit on ink (good). ORANGE = your lines where there is NO ink (misplaced or invented). "
            "BLUE = ink you did not cover (a missing wall/block, or an endpoint that stops short). Ink inside marker circles is ignored.\n"
            f"Current score: precision {sc['precision']}, recall {sc['recall']}.\n"
            f"Current layout JSON:\n{json.dumps(layout)}\n\n"
            "Return the full corrected layout. Move misplaced endpoints onto the ink, add what is missing, delete what is invented. Keep gaps as gaps."
        )
        layout, meta = claude_call([im, ov], fix, args.model, args.effort)

    layout, sc, rnd = best
    report = {"best_round": rnd, "rounds": log, "checks": checks(layout, h / w), "notes": layout["notes"]}
    (out / "layout.json").write_text(json.dumps(layout, indent=1))
    (out / "report.json").write_text(json.dumps(report, indent=1))
    write_viewer(out / "map.html", im, layout, report)
    print(f"[best] round {rnd}: f1={sc['f1']}")
    print("[checks]", json.dumps(report["checks"]))
    print(f"[notes] {layout['notes']}")
    print(f"[out] {out}/map.html")
    if args.open:
        subprocess.run(["open", str(out / "map.html")])


if __name__ == "__main__":
    main()
