"""Match on what a fix fixed: shared fixed tags, then problem-tag overlap, then bge-m3, then newest."""
import os
import re
import sys

os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, os.path.dirname(__file__))
from sentence_transformers import SentenceTransformer  # noqa: E402

import items as data  # noqa: E402

model = SentenceTransformer("BAAI/bge-m3", device="cpu")


def emb(xs):
    return model.encode(xs, normalize_embeddings=True)


store = []
for age, (iid, mp, rnd, mb, sb, fix, ma, sa) in enumerate(data.RAW):  # RAW is newest first
    before = data.tags(mb, sb, mp)
    fixed = {f"rule_{i}" for i in mb if i not in ma}
    if data.gap(sa) <= data.gap(sb) - 3:
        fixed |= {t for t in before if not t.startswith("rule_")}
    store.append(dict(id=iid, map=mp, round=rnd, tags=before, fixed=fixed, age=age, fix=fix,
                      text=data.problem_text(rnd, mb, sb, mp) + " " + data.cause_text(mb, sb, mp),
                      helped=data.helped(mb, sb, ma, sa),
                      drop=(data.misses(mb, sb) - data.misses(ma, sa), data.gap(sb) - data.gap(sa))))
V = emb([s["text"] for s in store])
mode = sys.argv[1] if len(sys.argv) > 1 else "app"
print("not helped (stored, never shown):", [s["id"] for s in store if not s["helped"]])
for name, mp, rnd, must, share, _ in data.CASES:
    q = data.problem_text(rnd, must, share, mp) + " " + data.cause_text(must, share, mp)
    qt = data.tags(must, share, mp)
    sims = V @ emb([q])[0]
    home = mp.removesuffix("_m")
    ok = [i for i, s in enumerate(store) if s["round"] == rnd and s["helped"]
          and (mode == "app" or s["map"] != home) and s["fixed"] & qt]

    def key(i):
        s = store[i]
        jac = len(s["tags"] & qt) / len(s["tags"] | qt)
        return (-len(s["fixed"] & qt), -round(jac, 6), -s["drop"][0], -round(s["drop"][1], 1),
                -round(float(sims[i]), 4), s["age"], s["id"])

    ok.sort(key=key)
    shown, seen = [], set()
    for i in ok:
        sig = re.sub(r"[\d.]+", "#", store[i]["fix"])
        if sig not in seen:
            seen.add(sig)
            shown.append(i)
    # what the same filter would also have let in without the outcome check
    bad = [store[i]["id"] for i, s in enumerate(store) if s["round"] == rnd and not s["helped"]
           and (mode == "app" or s["map"] != home) and s["fixed"] & qt]
    print(f"\n{name}  tags {sorted(qt)}")
    print("  shown: " + ("; ".join(f"{store[i]['id']} [{store[i]['fix']}] fixed {sorted(store[i]['fixed'] & qt)} cos {sims[i]:.3f}"
                                   for i in shown[:3]) or "(none)"))
    if len(shown) > 3:
        print(f"  also matched, not shown: {[store[i]['id'] for i in shown[3:]]}")
    dup = [store[i]["id"] for i in ok if i not in shown]
    if dup:
        print(f"  dropped as the same kind of fix: {dup}")
    if bad:
        print(f"  kept out, did not help: {bad}")
