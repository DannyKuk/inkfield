# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - the 2-minute non-gamer test.

    uv run demo.py sketches/<photo>            # sketch -> 3D -> 600 bot rounds -> one page, opened in the browser
    uv run demo.py sketches/<photo> --reuse    # skip the Claude call if this sketch was already traced

Output: out/<name>-<model>/demo.html (plus map.html = walkable 3D, replay.html = bot rounds)
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

import replay  # noqa: E402
import spike  # noqa: E402


def verdict(stats: dict, checks: dict) -> tuple[str, str, str, list[str]]:
    a = stats["A_win_pct"]
    lo, hi = stats["ci95"]
    near_x = stats["kills_near_X_pct"]
    why = []
    if checks.get("spawns_see_each_other"):
        why.append("The two teams can see each other straight from where they start, so rounds are decided in the first seconds.")
    for p in checks.get("paths", []):
        if p.get("spawn_a") and p.get("spawn_b") and p.get("imbalance_pct", 0) >= 8:
            near, far = ("A", "B") if p["spawn_a"] < p["spawn_b"] else ("B", "A")
            why.append(f"Team {near} reaches the goal ({p['objective']}) much sooner than team {far} "
                       f"({min(p['spawn_a'], p['spawn_b']):.0f} m vs {max(p['spawn_a'], p['spawn_b']):.0f} m walk).")
    if near_x < 1:
        why.append("None of the fights happen at the goal. The goal does not matter on this map yet.")
    elif near_x < 25:
        why.append(f"Only {near_x:.0f}% of the fights happen near the goal; the rest happen on the way there.")

    even = lo <= 50 <= hi or abs(a - 50) < 5
    if even and not why:
        return "fair", "Looks fair", f"Both teams win about half the time (team A {a:.0f}% of 600 simulated rounds).", why
    if even:
        return ("warn", "Even, but for the wrong reason",
                f"Both teams win about half the time (team A {a:.0f}% of 600 simulated rounds), but not because the map is well balanced:", why)
    win, pct = ("A", a) if a > 50 else ("B", 100 - a)
    if not why:
        why.append("The walking distances are similar, so the difference comes from cover and sightlines along the routes. Watch a few rounds below.")
    return "unfair", f"Unfair: team {win} wins {pct:.0f}% of the time", f"In 600 simulated rounds team {win} won {pct:.0f}% (a fair map is about 50%). Why:", why


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("sketch", type=Path)
    ap.add_argument("--model", default="opus")
    ap.add_argument("--reuse", action="store_true", help="reuse an existing trace of this sketch")
    ap.add_argument("--rounds", type=int, default=600)
    args = ap.parse_args()

    out = ROOT / "out" / f"{args.sketch.stem}-{args.model}"
    t0 = time.time()
    if not (args.reuse and (out / "layout.json").exists()):
        print("1/3  Claude is reading the drawing (about 30-90 s)...", flush=True)
        r = subprocess.run([sys.executable, str(ROOT / "spike.py"), str(args.sketch), "--model", args.model, "--rounds", "2"])
        if r.returncode:
            sys.exit("tracing failed")
    else:
        print("1/3  reusing the existing trace", flush=True)

    im = spike.load_image(args.sketch)
    w, h = im.size
    layout = json.loads((out / "layout.json").read_text())
    report = json.loads((out / "report.json").read_text())

    print(f"2/3  playing {args.rounds} bot rounds...", flush=True)
    packed = replay.pack("Your drawing", layout, h / w, rounds=10, stats_rounds=args.rounds)
    (out / "replay.html").write_text((ROOT / "replay_template.html").read_text().replace("__DATA__", json.dumps([packed])))

    print("3/3  building the page", flush=True)
    tone, head, line, why = verdict(packed["stats"], report["checks"])
    thumb = im.copy()
    thumb.thumbnail((900, 900))
    buf = io.BytesIO()
    thumb.save(buf, "JPEG", quality=80)
    sketch_uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    prec = report["rounds"][report["best_round"]]["precision"]
    page = (ROOT / "demo_template.html").read_text()
    for k, v in {
        "__SKETCH__": sketch_uri, "__HEAD__": head, "__LINE__": line,
        "__WHY__": "".join(f"<li>{x}</li>" for x in why),
        "__TONE__": tone,
        "__META__": f"Traced by Claude in {sum(r['seconds'] for r in report['rounds']):.0f} s, "
                    f"{prec:.0%} of the traced lines sit on your ink (self-check). {args.rounds} bot rounds in {packed['stats']['secs']:.0f} s.",
    }.items():
        page = page.replace(k, v)
    (out / "demo.html").write_text(page)
    print(f"done in {time.time() - t0:.0f} s -> {out / 'demo.html'}")
    subprocess.run(["open", str(out / "demo.html")])


if __name__ == "__main__":
    main()
