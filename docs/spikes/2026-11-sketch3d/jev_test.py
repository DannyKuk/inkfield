# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - is Jev (typesafe/jev-1.14, OpenRouter Decisions API) good at our small decisions?

1. letters: 28 cutouts from both sketches -> A / B / X / other (answers checked by eye).
2. block or room: closed shapes -> solid cover block or room with a missing door (+ 2 drawn rooms).
3. obstacle round: code generates ~16 small edits on the corner-spawn map, bots score all of them (free),
   Jev rates each one; does Jev's ranking match the bots?

Hard budget cap: stops before a call if the spend so far is over CAP_USD. Key from ~/code/map-prototyper/.env, never printed.
"""
import base64
import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bots
import diag_test
import luna_fix as lf

ROOT = Path(__file__).parent
OUT = ROOT / "out" / "jev"
MODEL = "typesafe/jev-1.14"
CAP_USD = 0.02
spent = 0.0
calls = []


def decide(state, questions, label):
    global spent
    if spent > CAP_USD:
        sys.exit(f"budget cap ${CAP_USD} reached (spent ${spent:.5f}), stopping")
    key = lf.env()["OPENROUTER_API_KEY"]
    body = {"model": MODEL, "state": state, "questions": questions}
    req = urllib.request.Request("https://openrouter.ai/api/alpha/decisions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    t0 = time.time()
    try:
        res = json.loads(urllib.request.urlopen(req, timeout=180).read())
    except urllib.error.HTTPError as e:
        sys.exit(f"{label}: HTTP {e.code} {e.read().decode()[:300]}")
    u = res.get("usage", {})
    cost = float(u.get("cost") or 0)
    spent += cost
    calls.append({"label": label, "model": res.get("model"), "seconds": round(time.time() - t0, 2), "input_tokens": u.get("input_tokens"), "cost": cost})
    print(f"  [{label}] {res.get('model')} {calls[-1]['seconds']}s, {u.get('input_tokens')} tokens in, ${cost:.6f} (total ${spent:.6f})")
    return res["answers"]


def img_part(path_or_im):
    im = Image.open(path_or_im) if isinstance(path_or_im, (str, Path)) else path_or_im
    import io
    im = im.convert("RGB")
    im.thumbnail((512, 512))
    sq = Image.new("RGB", (512, 512), im.getpixel((0, 0)))  # pad to a square on the cutout's own background
    sq.paste(im, ((512 - im.width) // 2, (512 - im.height) // 2))
    im = sq
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}}


# ------------------------------------------------------------- 1 letters ----
TRUTH = {0: "B", 2: "X", 4: "A", 12: "B", 14: "A", 16: "X"}  # everything else is "other" (checked by eye)
LETTERS = {"A": "the hand-drawn capital letter A (marks team A's spawn)",
           "B": "the hand-drawn capital letter B (marks team B's spawn)",
           "X": "a hand-drawn X or cross (marks the objective)",
           "other": "anything else: a drawn shape (triangle, box), a line, the paper edge, the desk or background"}


def test_letters():
    idx = json.loads((OUT / "crops.json").read_text())
    rows = []
    for sk in ("map.png", "tua.HEIC"):
        items = [(k, c) for k, c in enumerate(idx) if c["sketch"] == sk]
        state = ["Small cutouts from a hand-drawn game map. Each cutout is labelled before its image."]
        qs = {}
        for k, c in items:
            state += [f"Cutout {c['name']}:", img_part(OUT / f"{c['name']}.png")]
            qs[c["name"]] = {"type": "choice", "instructions": f"What does cutout {c['name']} show?", "criteria": LETTERS}
        ans = decide(state, qs, f"letters {sk}")
        for k, c in items:
            a = ans.get(c["name"], {})
            got = a.get("choice") if a.get("type") == "choice" else "NO ANSWER"
            p = a.get("probabilities", {}).get(got, 0) if got != "NO ANSWER" else 0
            rows.append({"k": k, "name": c["name"], "truth": TRUTH.get(k, "other"), "jev": got, "p": round(p, 2)})
    right = sum(r["truth"] == r["jev"] for r in rows)
    print(f"letters: {right}/{len(rows)} right")
    for r in rows:
        if r["truth"] != r["jev"] or r["p"] < 0.8:
            print(f"   {r['k']:2d} {r['name']}: truth {r['truth']}, Jev {r['jev']} (p={r['p']})")
    return {"right": right, "n": len(rows), "rows": rows}


# ------------------------------------------------------- 2 block or room ----
def room_sketch(door: bool) -> Image.Image:
    """A room-sized wall rectangle drawn like a sketch, with or without a door gap, next to a small cover box for scale."""
    im = Image.new("RGB", (480, 320), "white")
    d = ImageDraw.Draw(im)
    pts = [(40, 40), (330, 40), (330, 280), (40, 280)]
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        if door and i == 2:
            d.line([a, (230, 280)], fill="black", width=3); d.line([(160, 280), b], fill="black", width=3)
        else:
            d.line([a, b], fill="black", width=3)
    d.rectangle([390, 140, 420, 170], outline="black", width=3)  # small cover box for scale
    d.text((340, 290), "(small box on the right = cover)", fill="gray")
    return im


def test_block_room():
    idx = json.loads((OUT / "crops.json").read_text())
    shapes = {f"crop_{k}": Image.open(OUT / f"{idx[k]['name']}.png") for k in (1, 3, 11, 13, 15, 18)}
    truth = {k: "solid_block" for k in shapes}
    shapes["room_no_door"], truth["room_no_door"] = room_sketch(False), "room"
    shapes["room_with_door"], truth["room_with_door"] = room_sketch(True), "room"
    state = ["Closed shapes from hand-drawn shooter maps. Small closed shapes usually mean a solid cover block; "
             "big wall outlines usually mean a room (players walk inside). Each image is labelled before it."]
    qs = {}
    for k, im in shapes.items():
        state += [f"Shape {k}:", img_part(im)]
        qs[k] = {"type": "choice", "instructions": f"Is shape {k} a solid cover block or a room players can walk into?",
                 "criteria": {"solid_block": "a solid block (cover) players stand behind", "room": "a room enclosed by walls, meant to be walked into"}}
    ans = decide(state, qs, "block or room")
    rows = []
    for k in shapes:
        a = ans.get(k, {})
        got = a.get("choice", "NO ANSWER")
        rows.append({"shape": k, "truth": truth[k], "jev": got, "p": round(a.get("probabilities", {}).get(got, 0), 2)})
        print(f"   {k}: truth {truth[k]}, Jev {got} (p={rows[-1]['p']})")
    return {"right": sum(r["truth"] == r["jev"] for r in rows), "n": len(rows), "rows": rows}


# ------------------------------------------------------- 3 obstacle round ----
def candidates(lay: dict, m: bots.Map) -> list:
    """Small edits a code generator can enumerate: shrink / change height / remove each cover, add low cover around X."""
    out = []
    W, H = m.w_m, m.h_m
    xm = lf.to_m(m, *[next(q for q in lay["markers"] if q["kind"] == "objective")[k] for k in ("x", "y")])
    for i, b in enumerate(lay["blocks"]):
        xs, ys = [p[0] for p in b["points"]], [p[1] for p in b["points"]]
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        where = lf.to_m(m, cx, cy)
        L = json.loads(json.dumps(lay))
        L["blocks"][i]["points"] = [[cx + (x - cx) * 0.6, cy + (y - cy) * 0.6] for x, y in b["points"]]
        out.append({"id": f"shrink_{i}", "text": f"Shrink cover {i} ({b['height']}, at {where}) to 60% of its size", "layout": L, "cost": 3})
        other = "full" if b["height"] == "low" else "low"
        L = json.loads(json.dumps(lay)); L["blocks"][i]["height"] = other
        out.append({"id": f"height_{i}", "text": f"Change cover {i} (at {where}) from {b['height']} to {other}", "layout": L, "cost": 3})
        L = json.loads(json.dumps(lay)); del L["blocks"][i]
        out.append({"id": f"remove_{i}", "text": f"Remove cover {i} ({b['height']}, at {where})", "layout": L, "cost": 5})
    for name, (dx, dy) in {"west": (-5, 0), "east": (5, 0), "north": (0, -5), "south": (0, 5)}.items():
        fx = {"title": "", "actions": [{"op": "add_cover", "team": "none", "index": -1, "x": xm[0] + dx, "y": xm[1] + dy,
                                        "w": 2.5 if dy else 1.2, "d": 1.2 if dy else 2.5, "x2": 0, "y2": 0, "height": "low"}]}
        L, problem, _ = lf.apply_fix(lay, m, fx)
        if L is not None:
            out.append({"id": f"add_low_{name}", "text": f"Add low cover 5 m {name} of X at ({xm[0] + dx:.0f}, {xm[1] + dy:.0f})", "layout": L, "cost": 3})
    return out


def flow_score(a, a_sw, near_x, los):
    fair = abs((a + (100 - a_sw)) / 2 - 50)
    return round(fair + max(0, 25 - near_x) + (25 if los else 0), 1)


def test_obstacles():
    tua = json.loads((ROOT / "out/tua-opus/layout.json").read_text())
    m0 = bots.Map(tua, 0.75)
    reach = np.isfinite(m0.field(m0.x, np.ones((m0.rows, m0.cols))))
    ok = diag_test.clear_cells(m0, reach)
    ys, xs = np.nonzero(ok)
    spot = lambda cy, cx: tuple(min(np.argwhere(ok), key=lambda c: math.hypot(c[0] - cy, c[1] - cx)))
    base = diag_test.setup(tua, m0, ok, spot(ys.max(), xs.min()), spot(ys.min(), xs.max()))  # A bottom-left, B top-right
    N = 600

    def measure(lay):
        r, rs = bots.run("x", lay, 0.75, N), bots.run("x", bots.swap(lay), 0.75, N)
        mm = r["_map"]
        los = bool(mm.los(mm.spawn["A"], mm.spawn["B"]))
        return {"A": r["A_win_pct"], "A_sw": rs["A_win_pct"], "near_x": r["kills_near_X_pct"], "los": los,
                "score": flow_score(r["A_win_pct"], rs["A_win_pct"], r["kills_near_X_pct"], los), "_r": r}

    b = measure(base)
    mb = b["_r"]["_map"]
    b["_r"]["spawn_los"] = b["los"]
    b["_r"]["_kills"] = [k for s in range(0, N, 4) for k in bots.play_round(mb, s)["kills"]]
    print(f"obstacle round base (corner spawns): A {b['A']}% / swapped {b['A_sw']}%, near X {b['near_x']}% -> score {b['score']}")
    cands = candidates(base, mb)
    for c in cands:
        c.update({k: v for k, v in measure(c["layout"]).items() if not k.startswith("_")})
        c["gain"] = round(b["score"] - c["score"], 1)
        print(f"   bots: {c['id']:14s} gain {c['gain']:6.1f}  (A {c['A']}%, near X {c['near_x']}%)  {c['text']}")
    goal = ("Goal: make more fights happen near X and keep the map fair (team A should win ~50% from either side). "
            "The spawns are already placed well; only the cover may change.")
    state = [goal, lf.describe(base, mb, b["_r"]), "Candidate edits:"] + [f"{c['id']}: {c['text']}" for c in cands]
    levels = ["makes it clearly worse", "no real effect", "somewhat better", "much better"]
    qs = {c["id"]: {"type": "score", "instructions": f"How does edit {c['id']} ({c['text']}) change the map for the goal?", "criteria": levels}
          for c in cands}
    qs["best"] = {"type": "choice", "instructions": "Which single edit best serves the goal?", "criteria": {c["id"]: c["text"] for c in cands}}
    ans = decide(state, qs, "obstacle ranking")
    for c in cands:
        a = ans.get(c["id"], {})
        c["jev"] = round(a.get("score", float("nan")), 2) if a.get("type") == "score" else float("nan")
    gains, jev = np.array([c["gain"] for c in cands]), np.array([c["jev"] for c in cands])
    rank = lambda v: np.argsort(np.argsort(v))
    rho = float(np.corrcoef(rank(gains), rank(jev))[0, 1])
    top_bots = sorted(cands, key=lambda c: -c["gain"])[:3]
    top_jev = sorted(cands, key=lambda c: -c["jev"])[:3]
    best = ans.get("best", {}).get("choice")
    print(f"   Spearman rank correlation Jev vs bots: {rho:.2f} (0 = random, 1 = perfect)")
    print(f"   bots' top 3: {[c['id'] for c in top_bots]}  |  Jev's top 3: {[c['id'] for c in top_jev]}  |  Jev's 'best': {best}")
    best_c = next((c for c in cands if c["id"] == best), None)
    if best_c:
        print(f"   Jev's 'best' is #{sorted(cands, key=lambda c: -c['gain']).index(best_c) + 1} of {len(cands)} by the bots (gain {best_c['gain']})")
    return {"base": {k: v for k, v in b.items() if not k.startswith("_")}, "spearman": round(rho, 2), "best": best,
            "candidates": [{k: v for k, v in c.items() if k != "layout"} for c in cands]}


# ------------------------------------------- 3b obstacle round, fair spread ----
def test_obstacles_spread():
    """Original paper map (spawns see each other): candidates with real, different effects, so a ranking can be judged."""
    lay = json.loads((ROOT / "out/tua-opus/layout.json").read_text())
    m = bots.Map(lay, 0.75)
    N = 600

    def measure(L):
        r, rs = bots.run("x", L, 0.75, N), bots.run("x", bots.swap(L), 0.75, N)
        mm = r["_map"]
        los = bool(mm.los(mm.spawn["A"], mm.spawn["B"]))
        return {"A": r["A_win_pct"], "A_sw": rs["A_win_pct"], "near_x": r["kills_near_X_pct"], "los": los,
                "score": flow_score(r["A_win_pct"], rs["A_win_pct"], r["kills_near_X_pct"], los), "_r": r}

    b = measure(lay)
    b["_r"]["spawn_los"] = b["los"]
    b["_r"]["_kills"] = [k for s in range(0, N, 4) for k in bots.play_round(m, s)["kills"]]
    mk = {q["kind"]: lf.to_m(m, q["x"], q["y"]) for q in lay["markers"]}
    (ax, ay), (bx, by), (xx, xy) = mk["spawn_a"], mk["spawn_b"], mk["objective"]
    cands = []
    ux, uy = (bx - ax), (by - ay)
    L_ = math.hypot(ux, uy)
    px, py = -uy / L_, ux / L_  # perpendicular to the spawn-to-spawn line
    for t in (0.3, 0.4, 0.5, 0.6, 0.7):
        cx, cy = ax + ux * t, ay + uy * t
        for h in ("full", "low"):
            fx = {"actions": [{"op": "add_wall" if h == "full" else "add_cover", "team": "none", "index": -1,
                               "x": cx - px * 2 if h == "full" else cx, "y": cy - py * 2 if h == "full" else cy,
                               "x2": cx + px * 2 if h == "full" else 0, "y2": cy + py * 2 if h == "full" else 0,
                               "w": 0 if h == "full" else 2.5, "d": 0 if h == "full" else 2.5, "height": "low"}]}
            Lx, problem, _ = lf.apply_fix(lay, m, fx)
            if Lx is not None:
                what = "a 4 m wall (blocks sight)" if h == "full" else "a 2.5 m low cover box"
                cands.append({"id": f"{'wall' if h == 'full' else 'low'}_{int(t * 100)}", "text": f"Add {what} at ({cx:.0f}, {cy:.0f}), {int(t * 100)}% of the way from spawn A to spawn B", "layout": Lx})
    for name, (dx, dy) in {"west": (-5, 0), "east": (5, 0), "south": (0, 5)}.items():
        fx = {"actions": [{"op": "add_cover", "team": "none", "index": -1, "x": xx + dx, "y": xy + dy, "w": 2.5, "d": 1.2, "x2": 0, "y2": 0, "height": "low"}]}
        Lx, problem, _ = lf.apply_fix(lay, m, fx)
        if Lx is not None:
            cands.append({"id": f"x_cover_{name}", "text": f"Add low cover 5 m {name} of X at ({xx + dx:.0f}, {xy + dy:.0f})", "layout": Lx})
    for i, blk in enumerate(lay["blocks"]):
        other = "full" if blk["height"] == "low" else "low"
        Lx = json.loads(json.dumps(lay)); Lx["blocks"][i]["height"] = other
        cands.append({"id": f"height_{i}", "text": f"Change cover {i} from {blk['height']} to {other}", "layout": Lx})
    print(f"obstacle round (paper map, spawns see each other): A {b['A']}% / swapped {b['A_sw']}%, near X {b['near_x']}%, sight {b['los']} -> score {b['score']}")
    for c in cands:
        c.update({k: v for k, v in measure(c["layout"]).items() if not k.startswith("_")})
        c["gain"] = round(b["score"] - c["score"], 1)
        print(f"   bots: {c['id']:14s} gain {c['gain']:6.1f}  (A {c['A']}%/{c['A_sw']}%, near X {c['near_x']}%, sight {c['los']})")
    goal = ("Goal: the spawns can see each other, so rounds are decided at the spawn. Make the fights happen near X "
            "and keep the map fair (team A ~50% from either side). Only cover/walls may change in this round.")
    state = [goal, lf.describe(lay, m, b["_r"]), "Candidate edits:"] + [f"{c['id']}: {c['text']}" for c in cands]
    levels = ["makes it clearly worse", "no real effect", "somewhat better", "much better"]
    qs = {c["id"]: {"type": "score", "instructions": f"How does edit {c['id']} ({c['text']}) change the map for the goal?", "criteria": levels} for c in cands}
    qs["best"] = {"type": "choice", "instructions": "Which single edit best serves the goal?", "criteria": {c["id"]: c["text"] for c in cands}}
    ans = decide(state, qs, "obstacle ranking (spread)")
    for c in cands:
        a = ans.get(c["id"], {})
        c["jev"] = round(a.get("score", float("nan")), 2) if a.get("type") == "score" else float("nan")
    gains, jev = np.array([c["gain"] for c in cands]), np.array([c["jev"] for c in cands])
    rank = lambda v: np.argsort(np.argsort(v))
    rho = float(np.corrcoef(rank(gains), rank(jev))[0, 1])
    by_bots = sorted(cands, key=lambda c: -c["gain"])
    best = ans.get("best", {}).get("choice")
    print(f"   Spearman Jev vs bots: {rho:.2f}")
    for c in by_bots:
        print(f"     bots #{by_bots.index(c) + 1:2d} gain {c['gain']:6.1f} | Jev score {c['jev']:.2f} | {c['id']}")
    if best:
        print(f"   Jev's 'best' = {best}: #{[c['id'] for c in by_bots].index(best) + 1} of {len(cands)} by the bots")
    top_k = lambda lst, k: {c["id"] for c in lst[:k]}
    by_jev = sorted(cands, key=lambda c: -c["jev"])
    print(f"   overlap of top 5: {len(top_k(by_bots, 5) & top_k(by_jev, 5))}/5")
    return {"spearman": round(rho, 2), "best": best, "candidates": [{k: v for k, v in c.items() if k != "layout"} for c in cands]}


if __name__ == "__main__":
    if "--spread" in sys.argv:
        report = {"obstacles_spread": test_obstacles_spread(), "calls": calls, "spent_usd": round(spent, 6)}
        (OUT / "report_spread.json").write_text(json.dumps(report, indent=1, default=str))
        print(f"\nJev spend: ${spent:.6f}")
        sys.exit()
    report = {"letters": test_letters(), "block_or_room": test_block_room(), "obstacles": test_obstacles(), "calls": calls, "spent_usd": round(spent, 6)}
    (OUT / "report.json").write_text(json.dumps(report, indent=1, default=str))
    print(f"\nJev spend: ${spent:.6f} over {len(calls)} calls -> {OUT / 'report.json'}")
