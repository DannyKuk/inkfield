"""Compares Pyodide rule results with CPython's and prints the timing table."""

import json
import math
import statistics as st
import sys
from pathlib import Path

cp = json.loads(Path(sys.argv[1]).read_text())
pd = json.loads(Path(sys.argv[2]).read_text())


def diff(a, b, where):
    """Differences between two rule lists; numbers compared exactly, then within 1e-9."""
    out = []
    for ra, rb in zip(a, b, strict=True):
        for k in ra:
            va, vb = ra[k], rb[k]
            if va == vb:
                continue
            close = (
                isinstance(va, float)
                and isinstance(vb, float)
                and math.isclose(va, vb, abs_tol=1e-9)
            )
            out.append((where, ra["id"], k, va, vb, "close" if close else "DIFF"))
    return out


diffs, checks = [], 0
print(
    f"{'map':24s} {'cpy first':>9s} {'cpy drag':>8s} {'pyo first':>9s} {'pyo drag':>8s} {'ratio':>5s}"
)
cps, pys = [], []
for name, m in cp["maps"].items():
    p = pd["maps"][name]
    diffs += diff(m["rules"], p["rules"], name)
    checks += 1
    for i, (a, b) in enumerate(zip(m["drag_rules"], p["drag_rules"], strict=True)):
        diffs += diff(a, b, f"{name} drag{i}")
        checks += 1
    c, y = st.median(m["drag_s"]), st.median(p["drag_s"])
    cps += m["drag_s"]
    pys += p["drag_s"]
    print(
        f"{name:24s} {m['first_s'] * 1000:9.0f} {c * 1000:8.0f} {p['first_s'] * 1000:9.0f} {y * 1000:8.0f} {y / c:5.1f}"
    )
print(
    f"import: cpython {cp['import_s'] * 1000:.0f} ms, pyodide {pd['import_s'] * 1000:.0f} ms"
)
print(
    f"all drags: cpython median {st.median(cps) * 1000:.0f} max {max(cps) * 1000:.0f}; pyodide median {st.median(pys) * 1000:.0f} max {max(pys) * 1000:.0f} ms"
)
print(f"layouts checked: {checks} x 11 rules; differences: {len(diffs)}")
for d in diffs:
    print(d)
