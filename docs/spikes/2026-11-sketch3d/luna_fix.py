# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - can a cheap model (GPT-6 Luna via OpenRouter) make USEFUL map design decisions?

Bots find the problem (pure code) -> the model proposes 3 fixes from a small action set (add/remove cover,
cover height, add/remove wall) -> code validates and applies each fix -> bots replay -> did it get better?
Control: 3 random fixes of the same size, so we can tell real design from luck. Round 2 shows the model the
round-1 results (a small feedback loop).

Usage: uv run luna_fix.py [--n 600] [--rounds 2] [--case all|cover|xshift|tua]
Key + model: ~/code/map-prototyper/.env (OPENROUTER_API_KEY, MODEL). The key is never printed.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time
import urllib.request
from pathlib import Path

import numpy as np

import bots

ROOT = Path(__file__).parent
ENV = Path.home() / "code" / "map-prototyper" / ".env"
OUT = ROOT / "out" / "luna"


def env() -> dict:
    out = {}
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


# ------------------------------------------------------------- the model ----
ACTION = {
    "type": "object", "additionalProperties": False,
    "required": ["op", "team", "index", "x", "y", "w", "d", "x2", "y2", "height"],
    "properties": {
        "op": {"type": "string", "enum": ["move_spawn", "move_objective", "add_cover", "set_cover_height", "add_wall", "remove_cover", "remove_wall"]},
        "team": {"type": "string", "enum": ["A", "B", "none"], "description": "move_spawn: which spawn; else none"},
        "index": {"type": "integer", "description": "cover or wall index for remove/set; -1 otherwise"},
        "x": {"type": "number", "description": "move_*: new x in m; add_cover: centre x; add_wall: start x"},
        "y": {"type": "number", "description": "move_*: new y in m; add_cover: centre y; add_wall: start y"},
        "w": {"type": "number", "description": "add_cover: width (x) in m; else 0"},
        "d": {"type": "number", "description": "add_cover: depth (y) in m; else 0"},
        "x2": {"type": "number", "description": "add_wall: end x in m; else 0"},
        "y2": {"type": "number", "description": "add_wall: end y in m; else 0"},
        "height": {"type": "string", "enum": ["low", "full"], "description": "cover height (add_cover, set_cover_height)"},
    },
}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["diagnosis", "fixes"],
    "properties": {
        "diagnosis": {"type": "string"},
        "fixes": {"type": "array", "minItems": 3, "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["title", "reason", "expected_effect", "actions"],
            "properties": {
                "title": {"type": "string"}, "reason": {"type": "string"}, "expected_effect": {"type": "string"},
                "actions": {"type": "array", "minItems": 1, "maxItems": 3, "items": ACTION},
            }}},
    },
}
SYSTEM = """You are a level designer for a 5v5 tactical shooter. Team A and team B start at their spawns and fight over
objective X (hold it for 8 s or eliminate the other team). You get a map as an ASCII grid plus playtest results from
600 bot rounds. Propose exactly 3 DIFFERENT, small fixes (1-3 actions each) that address the stated goal.
The map is the user's own drawing, so change it as little as possible. Try the cheapest kind of change first and only
use a more expensive kind if cheaper ones can't fix the cause. Change cost (lower is better):
move a spawn 1 (+1 per 10 m moved), move X 2 (+1 per 10 m), add low cover 3, add full cover 4, change a cover's height 3,
add a wall 5, remove cover 5, remove a wall 6. A fix is judged by fairness and goal first, then by its total cost.
Rules: coordinates are metres, x to the right, y down, origin top-left. Low cover (~1 m) lets players move around it and
shoot over it; full cover (~3 m) blocks sight. Never block a spawn or X (keep 4 m clear), never seal off a route
completely, and keep spawns at least 15 m apart and at least 10 m from X; moved spawns and X must be on open floor. Prefer the smallest change that fixes the cause. Answer only via the JSON schema."""


def ask(cfg: dict, prompt: str) -> tuple[dict, dict]:
    body = {
        "model": cfg.get("MODEL", "openai/gpt-6-luna"),
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "fixes", "strict": True, "schema": SCHEMA}},
        "usage": {"include": True},
    }
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {cfg['OPENROUTER_API_KEY']}", "Content-Type": "application/json",
                                          "X-Title": "map-prototyper spike"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read())
    u = res.get("usage", {})
    meta = {"model": res.get("model"), "seconds": round(time.time() - t0, 1), "tokens_in": u.get("prompt_tokens"),
            "tokens_out": u.get("completion_tokens"), "cost_usd": u.get("cost")}
    return json.loads(res["choices"][0]["message"]["content"]), meta


# ------------------------------------------------------- map description ----
def ascii_map(m: bots.Map, step_m: float = 2.0) -> str:
    k = max(1, round(step_m / bots.CELL))
    rows = []
    special = {m.spawn["A"]: "A", m.spawn["B"]: "B", m.x: "X"}
    sp = {(r // k, c // k): ch for (r, c), ch in special.items()}
    for R in range(0, m.rows, k):
        line = ""
        for C in range(0, m.cols, k):
            if (R // k, C // k) in sp:
                line += sp[(R // k, C // k)]
            elif m.sight[R:R + k, C:C + k].any():
                line += "#"
            elif m.move[R:R + k, C:C + k].any():
                line += "c"
            else:
                line += "."
        rows.append(f"{R * bots.CELL:5.0f} {line}")
    head = "      " + "".join(str(int(C * bots.CELL) // 10 % 10) if (C * bots.CELL) % 10 == 0 else " " for C in range(0, m.cols, k))
    return "x (tens of m) ->\n" + head + "\n" + "\n".join(rows)


def to_m(m: bots.Map, x, y):
    return round(x / 1000 * m.w_m, 1), round(y / 1000 * m.h_m, 1)


def describe(lay: dict, m: bots.Map, r: dict) -> str:
    walls = [f"  wall {i}: ({to_m(m, w['x1'], w['y1'])}) -> ({to_m(m, w['x2'], w['y2'])})" for i, w in enumerate(lay["walls"])]
    covers = []
    for i, b in enumerate(lay["blocks"]):
        xs, ys = [p[0] for p in b["points"]], [p[1] for p in b["points"]]
        (x0, y0), (x1, y1) = to_m(m, min(xs), min(ys)), to_m(m, max(xs), max(ys))
        covers.append(f"  cover {i}: {b['height']}, x {x0}-{x1}, y {y0}-{y1}")
    mk = {q["kind"]: to_m(m, q["x"], q["y"]) for q in lay["markers"]}
    return "\n".join([
        f"Map {m.w_m:.0f} x {m.h_m:.0f} m. Spawn A at {mk['spawn_a']}, spawn B at {mk['spawn_b']}, objective X at {mk['objective']}.",
        "ASCII grid, 2 m per character: # = wall or full cover, c = low cover, . = open floor.",
        ascii_map(m), "Walls:", *walls, "Cover:", *covers, "", "Playtest (600 bot rounds):", metrics_text(r)])


def kill_zones(r: dict, m: bots.Map, top: int = 5) -> list:
    z = {}
    for k in r["_kills"]:
        cell = (round(k["pos"][1] * bots.CELL / 5) * 5, round(k["pos"][0] * bots.CELL / 5) * 5)
        z.setdefault(cell, {"A": 0, "B": 0})[k["victim"]] += 1
    n = max(1, len(r["_kills"]))
    best = sorted(z.items(), key=lambda kv: -sum(kv[1].values()))[:top]
    return [f"around ({x}, {y}) m: {round(100 * sum(v.values()) / n)}% of kills (A died {v['A']}x, B died {v['B']}x)" for (x, y), v in best]


def metrics_text(r: dict) -> str:
    return "\n".join([
        f"- Team A wins {r['A_win_pct']}% (95% CI {r['ci95']}); 50% = fair.",
        f"- Shortest walk to X: A {r['static_A_m']} m, B {r['static_B_m']} m.",
        f"- Spawns can see each other: {'YES' if r['spawn_los'] else 'no'}.",
        f"- Average round {r['avg_round_s']} s, first contact after {r['first_contact_s']} s, {r['kills_near_X_pct']}% of kills within 8 m of X.",
        "- Where kills happen: " + "; ".join(kill_zones(r, r["_map"]))])


# ------------------------------------------------------- apply + evaluate ----
def play(name, lay, aspect, n):
    r = bots.run(name, lay, aspect, n)
    m = r["_map"]
    r["_kills"] = [k for s in range(0, n, 4) for k in bots.play_round(m, s)["kills"]]
    r["spawn_los"] = bool(m.los(m.spawn["A"], m.spawn["B"]))
    return r


def apply_fix(lay: dict, m: bots.Map, fix: dict) -> tuple[dict | None, str]:
    """Validate in code (bounds, sizes, keep spawns and X clear) and apply. Returns (layout, problem)."""
    L = json.loads(json.dumps(lay))
    W, H = m.w_m, m.h_m
    n = lambda x, y: [round(x / W * 1000, 1), round(y / H * 1000, 1)]
    keep = [to_m(m, q["x"], q["y"]) for q in lay["markers"]]
    remove_c, remove_w = set(), set()
    cost = 0.0
    for a in fix["actions"]:
        op = a["op"]
        if op in ("move_spawn", "move_objective"):
            kind = "objective" if op == "move_objective" else {"A": "spawn_a", "B": "spawn_b"}.get(a["team"])
            mk = next((q for q in L["markers"] if q["kind"] == kind), None)
            if mk is None:
                return None, f"bad spawn team {a['team']}", 0
            if not (1 <= a["x"] <= W - 1 and 1 <= a["y"] <= H - 1):
                return None, "moved outside the map", 0
            r_, c_ = round(a["y"] / H * (m.rows - 1)), round(a["x"] / W * (m.cols - 1))
            if m.move[r_, c_]:
                return None, f"{kind} moved onto a wall, cover or outside the outline", 0
            ox, oy = to_m(m, mk["x"], mk["y"])
            cost += (1 if op == "move_spawn" else 2) + math.hypot(a["x"] - ox, a["y"] - oy) / 10
            mk["x"], mk["y"] = n(a["x"], a["y"])
            continue
        cost += {"add_cover": 3 if a["height"] == "low" else 4, "set_cover_height": 3, "add_wall": 5, "remove_cover": 5, "remove_wall": 6}[op]
        if op == "add_cover":
            if not (0.5 <= a["w"] <= 14 and 0.5 <= a["d"] <= 14):
                return None, f"cover size {a['w']}x{a['d']} m out of range", 0
            x0, y0, x1, y1 = a["x"] - a["w"] / 2, a["y"] - a["d"] / 2, a["x"] + a["w"] / 2, a["y"] + a["d"] / 2
            if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
                return None, "cover outside the map", 0
            for kx, ky in keep:
                if math.hypot(max(x0 - kx, 0, kx - x1), max(y0 - ky, 0, ky - y1)) < 4:
                    return None, "cover within 4 m of a spawn or X", 0
            L["blocks"].append({"points": [n(x0, y0), n(x1, y0), n(x1, y1), n(x0, y1)], "height": a["height"]})
        elif op in ("remove_cover", "set_cover_height"):
            if not 0 <= a["index"] < len(lay["blocks"]):
                return None, f"no cover {a['index']}", 0
            if op == "remove_cover":
                remove_c.add(a["index"])
            else:
                L["blocks"][a["index"]]["height"] = a["height"]
        elif op == "add_wall":
            if math.hypot(a["x2"] - a["x"], a["y2"] - a["y"]) > 25 or not all(0 <= v <= lim for v, lim in ((a["x"], W), (a["x2"], W), (a["y"], H), (a["y2"], H))):
                return None, "wall too long or outside the map", 0
            for kx, ky in keep:
                if bots.Map._seg_dist(kx, ky, a["x"], a["y"], a["x2"], a["y2"]) < 4:
                    return None, "wall within 4 m of a spawn or X", 0
            L["walls"].append(dict(zip(("x1", "y1"), n(a["x"], a["y"]))) | dict(zip(("x2", "y2"), n(a["x2"], a["y2"]))))
        elif op == "remove_wall":
            if not 0 <= a["index"] < len(lay["walls"]):
                return None, f"no wall {a['index']}", 0
            remove_w.add(a["index"])
    L["blocks"] = [b for i, b in enumerate(L["blocks"]) if i not in remove_c]
    L["walls"] = [w for i, w in enumerate(L["walls"]) if i not in remove_w]
    pos = {q["kind"]: to_m(m, q["x"], q["y"]) for q in L["markers"]}
    if math.dist(pos["spawn_a"], pos["spawn_b"]) < 15 or min(math.dist(pos[k], pos["objective"]) for k in ("spawn_a", "spawn_b")) < 10:
        return None, "spawns must be 15 m apart and 10 m from X", 0
    test = bots.Map(L, H / W)
    if not all(math.isfinite(v) and v > 0 for v in test.static_path_m.values()):
        return None, "a spawn can no longer reach X", 0
    return L, "", round(cost, 1)


def random_fix(m: bots.Map, rng: random.Random) -> dict:
    acts = []
    for _ in range(rng.randint(1, 2)):
        acts.append({"op": "add_cover", "index": -1, "x": rng.uniform(5, m.w_m - 5), "y": rng.uniform(5, m.h_m - 5),
                     "w": rng.uniform(1.5, 5), "d": rng.uniform(1.5, 5), "x2": 0, "y2": 0, "height": rng.choice(["low", "full"])})
    return {"title": "random", "reason": "", "expected_effect": "", "actions": acts}


def score(case: dict, r: dict) -> float:
    """Lower is better. Balance cases: distance from 50%. Spawn case: also fights near X and no spawn sightline."""
    s = abs(r["A_win_pct"] - 50)
    if case["goal_kind"] == "flow":
        s += (25 if r["spawn_los"] else 0) + max(0, 25 - r["kills_near_X_pct"])
    return round(s, 1)


# --------------------------------------------------------------------- run ----
def cases() -> dict:
    tua = json.loads((ROOT / "out/tua-opus/layout.json").read_text())
    return {
        "cover": {"layout": bots.test_map(a_side_cover=False), "aspect": 0.6, "goal_kind": "balance",
                  "goal": "Make the map fair (team A should win close to 50%). Do not move spawns or X."},
        "xshift": {"layout": bots.test_map(550), "aspect": 0.6, "goal_kind": "balance",
                   "goal": "Make the map fair (team A should win close to 50%). X may NOT be moved; change cover and walls only."},
        "tua": {"layout": tua, "aspect": 0.75, "goal_kind": "flow",
                "goal": "The spawns can see each other, so rounds are decided at the spawn and almost no fights happen near X. "
                        "Make the fights happen around X while keeping the map fair (A ~50%). Moving spawns and X is allowed (cheapest)."},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=600)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--case", default="all")
    ap.add_argument("--randoms", type=int, default=6, help="random fixes as the control")
    ap.add_argument("--model", default=None, help="override MODEL from .env")
    a = ap.parse_args()
    cfg = env()
    if a.model:
        cfg["MODEL"] = a.model
    assert cfg.get("OPENROUTER_API_KEY"), f"no OPENROUTER_API_KEY in {ENV}"
    OUT.mkdir(parents=True, exist_ok=True)
    report, spend = {}, 0.0
    for name, case in cases().items():
        if a.case not in ("all", name):
            continue
        print(f"\n=== {name}: {case['goal']}")
        base = play(f"{name} base", case["layout"], case["aspect"], a.n)
        m = base["_map"]
        bs = score(case, base)
        print(f"  before: A {base['A_win_pct']}%  spawn sight {base['spawn_los']}  near X {base['kills_near_X_pct']}%  round {base['avg_round_s']}s  -> score {bs}")
        rows, history = [], ""
        for rnd in range(1, a.rounds + 1):
            prompt = f"Goal: {case['goal']}\n\n{describe(case['layout'], m, base)}\n{history}"
            ans, meta = ask(cfg, prompt)
            spend += meta["cost_usd"] or 0
            print(f"  [round {rnd}] {meta['model']} {meta['seconds']}s, {meta['tokens_in']} in / {meta['tokens_out']} out, ${meta['cost_usd']}")
            print(f"  diagnosis: {ans['diagnosis']}")
            history = "\nYour earlier fixes and what the bots measured after each:\n"
            for i, fx in enumerate(ans["fixes"]):
                lay, problem, cost = apply_fix(case["layout"], m, fx)
                if lay is None:
                    row = {"round": rnd, "who": "luna", "title": fx["title"], "valid": False, "problem": problem, "fix": fx}
                    print(f"   luna fix {i + 1} INVALID ({problem}): {fx['title']}")
                    history += f"- '{fx['title']}': rejected by the validator ({problem}).\n"
                else:
                    r = play(fx["title"], lay, case["aspect"], a.n)
                    row = {"round": rnd, "who": "luna", "title": fx["title"], "reason": fx["reason"], "valid": True, "A": r["A_win_pct"],
                           "ci": r["ci95"], "spawn_los": r["spawn_los"], "near_x": r["kills_near_X_pct"], "round_s": r["avg_round_s"],
                           "score": score(case, r), "cost": cost, "fix": fx}
                    print(f"   luna fix {i + 1}: A {r['A_win_pct']}% {r['ci95']} sight {r['spawn_los']} nearX {r['kills_near_X_pct']}% -> score {row['score']} (was {bs}), change cost {cost} | {fx['title']}")
                    history += f"- '{fx['title']}' {json.dumps(fx['actions'])}: A wins {r['A_win_pct']}%, spawns see each other {r['spawn_los']}, {r['kills_near_X_pct']}% of kills near X, change cost {cost}.\n"
                rows.append(row)
            history += "Propose 3 new fixes that do better than these (you may build on the best one).\n"
        rng = random.Random(7)
        for i in range(a.randoms):
            for _ in range(200):  # resample until valid and on open floor, so the control is fair
                fx = random_fix(m, rng)
                ok = all(not m.move[min(m.rows - 1, round(q["y"] / bots.CELL)), min(m.cols - 1, round(q["x"] / bots.CELL))] for q in fx["actions"])
                lay, problem, cost = apply_fix(case["layout"], m, fx)
                if ok and lay is not None:
                    break
            r = play("random", lay, case["aspect"], a.n)
            rows.append({"who": "random", "valid": True, "A": r["A_win_pct"], "spawn_los": r["spawn_los"], "near_x": r["kills_near_X_pct"], "score": score(case, r)})
            print(f"   random {i + 1}: A {r['A_win_pct']}% sight {r['spawn_los']} nearX {r['kills_near_X_pct']}% -> score {rows[-1]['score']}")
        good = [r_ for r_ in rows if r_.get("who") == "luna" and r_.get("valid")]
        if good:
            best = min(good, key=lambda r_: (r_["score"], r_["cost"]))
            print(f"  BEST: '{best['title']}' A {best['A']}% nearX {best['near_x']}% sight {best['spawn_los']} score {best['score']} cost {best['cost']}")
            print(f"        actions: {json.dumps(best['fix']['actions'])}")
        report[name] = {"before": {"A": base["A_win_pct"], "spawn_los": base["spawn_los"], "near_x": base["kills_near_X_pct"], "score": bs}, "rows": rows}
    report["spend_usd"] = round(spend, 4)
    (OUT / "report.json").write_text(json.dumps(report, indent=1))
    print(f"\nmodel spend: ${spend:.4f}  ->  {OUT / 'report.json'}")


if __name__ == "__main__":
    main()
