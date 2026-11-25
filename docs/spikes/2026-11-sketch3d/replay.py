# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY SPIKE - builds out/bots/replay.html: watch recorded bot rounds on several maps."""
import base64
import io
import json
from pathlib import Path

import bots

ROOT = Path(__file__).parent


def png_uri(im):
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def pack(name, layout, aspect, rounds=12, stats_rounds=600):
    res = bots.run(name, layout, aspect, stats_rounds)
    m = res["_map"]
    recs = []
    for seed in range(1000, 1000 + rounds):
        r = bots.play_round(m, seed, record=True)
        recs.append({
            "winner": r["winner"], "how": r["how"], "t": r["t"], "plans": r["plans"],
            "frames": [[[b[0], b[1][0], b[1][1], int(b[2]), b[3][0].upper()] for b in fr] for fr in r["frames"]],
            "kills": [{"t": k["t"], "victim": k["victim"], "role": k["role"]} for k in r["kills"]],
        })
    heat = res["_heat"]
    stats = {k: v for k, v in res.items() if not k.startswith("_")}
    return {
        "name": name, "rows": m.rows, "cols": m.cols, "cell_m": bots.CELL, "dt": bots.DT,
        "base": png_uri(bots.draw_base(m, s=10)),
        "heat": [[int(v) for v in row] for row in heat],
        "x": m.x, "spawn": m.spawn,
        "lanes": {t: {str(k): v for k, v in m.lanes[t].items() if k != "hold_to_x"} for t in "AB"},
        "stats": stats, "rounds": recs,
    }


def main():
    tua = json.loads((ROOT / "out/tua-opus/layout.json").read_text())
    dig = json.loads((ROOT / "out/map-opus/layout.json").read_text())
    maps = [
        pack("Mirrored test map (should be ~50/50)", bots.test_map(), 0.6),
        pack("Test map: A side has no cover (paths equal)", bots.test_map(a_side_cover=False), 0.6),
        pack("Test map: X moved toward B", bots.test_map(550), 0.6),
        pack("Your digital sketch", dig, 384 / 683),
        pack("Your paper sketch (tua)", tua, 1125 / 1500),
    ]
    html = (ROOT / "replay_template.html").read_text().replace("__DATA__", json.dumps(maps))
    out = ROOT / "out" / "bots" / "replay.html"
    out.write_text(html)
    print(out)


if __name__ == "__main__":
    main()
