"""Per map and team, over the 16 versions: how often each route exists and is distinct from rush."""

import ast
import re
import sys
from collections import defaultdict

import numpy as np

print(
    "| Map | Team | Flank pair | Best distinct from rush | Alt distinct | Alt within 1.4x rush | Own within 1.4x | Alt share at T = 0.07 |"
)
print("|---|---|---|---|---|---|---|---|")
for path in sys.argv[1:]:
    name = re.sub(r"-r\d+-s\d+\.npz$", "", path.rsplit("/", 1)[-1])
    meta = ast.literal_eval(str(np.load(path)["meta"]))
    for team in "AB":
        c = defaultdict(int)
        shares = []
        for _, m in meta:
            t = m[team]
            c["pair"] += t["alt"] is not None
            c["best"] += t["best_distinct"] if t["alt"] is not None else t["flank_distinct"]
            c["alt"] += t["alt_distinct"]
            c["alt14"] += t["alt"] is not None and t["alt"] <= 1.4 * t["rush"]
            c["own14"] += t["own"] is not None and t["own"] <= 1.4 * t["rush"]
            if t["delta"] is not None:
                shares.append(1 / (1 + np.exp(min(t["delta"] / 0.07, 50))))
        n = len(meta)
        sh = f"{100 * min(shares):.0f}-{100 * max(shares):.0f}%" if shares else ""
        print(
            f"| {name} | {team} | {c['pair']}/{n} | {c['best']}/{n} | {c['alt']}/{n} | {c['alt14']}/{n} | {c['own14']}/{n} | {sh} |"
        )
