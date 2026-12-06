# ruff: noqa: E501
"""Builds docs/evals/overview.md and its two SVG charts from results.jsonl; every number comes from the log.

Latest run: per eval (safety: per sub-eval, named by its command) the run with the newest date, then the
newest position in the log. Spend: summed over the eval's runs, but a run whose paid lines are the same
as an earlier run's (a replay of recorded answers logs the recorded cost again) counts as $0.
"""

import argparse
import datetime
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.evals.results import RESULTS_PATH, read_results

EVALS_DIR = RESULTS_PATH.parent
ARM_NAMES = {"random": "Random", "claude-haiku-5-5": "Haiku 5.5", "openai/gpt-6-luna": "Luna"}
INK, MUTED, GRID, BLUE, RED, GREY = "#24292f", "#57606a", "#d0d7de", "#0969da", "#cf222e", "#8c959f"
FONT = 'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif"'

Row = dict[str, Any]


def arm_name(arm: str) -> str:
    return ARM_NAMES.get(arm, arm)


def _runs(rows: list[Row]) -> dict[str, list[Row]]:
    runs: dict[str, list[Row]] = {}
    for r in rows:
        runs.setdefault(r["run_id"], []).append(r)
    return runs


def _latest(rows: list[Row]) -> list[Row]:
    """Rows of the run with the newest date; the later one in the log wins a tie."""
    runs = list(_runs(rows).values())
    if not runs:
        return []
    best = max(range(len(runs)), key=lambda i: (runs[i][0]["date"], i))
    return runs[best]


def _sub(row: Row) -> str:
    m = re.search(r"eval_safety\s+(\w+)", row.get("command") or "")
    return m.group(1) if m else ""


def _vals(rows: list[Row], metric: str, **kw: Any) -> list[Row]:
    return [r for r in rows if r["metric"] == metric and all(r.get(k) == v for k, v in kw.items())]


def _sum(rows: list[Row], metric: str, **kw: Any) -> float:
    return sum(r["value"] for r in _vals(rows, metric, **kw))


def spend(rows: list[Row]) -> float:
    """Spend over distinct recorded runs; a replay with the same paid lines is not counted again."""
    seen: set[tuple[Any, ...]] = set()
    total = 0.0
    for run in _runs(rows).values():
        paid = tuple(
            sorted(
                (r["arm"], r["case"] or "", r["metric"], r["cost_usd"])
                for r in run
                if r.get("cost_usd")
            )
        )
        if not paid or paid in seen:
            continue
        seen.add(paid)
        total += sum(r["cost_usd"] for r in run if r.get("cost_usd"))
    return total


def _money(x: float) -> str:
    return "$0" if x == 0 else f"${x:.4f}" if x < 0.1 else f"${x:.2f}"


def _flags(run: list[Row]) -> str:
    out = [f for f in ("backfilled", "stale") if run and all(r.get(f) for r in run)]
    return f" ({', '.join(out)})" if out else ""


class Entry:
    def __init__(
        self, name: str, bar: str, result: str, verdict: str, cost: float, readme: tuple[str, ...]
    ):
        self.name, self.bar, self.result, self.verdict, self.cost, self.readme = (
            name,
            bar,
            result,
            verdict,
            cost,
            readme,
        )


def _verdict(passed: bool, run: list[Row]) -> str:
    return "stale" if any(r.get("stale") for r in run) else "pass" if passed else "fail"


def sketch_reading(rows: list[Row]) -> tuple[Entry | None, dict[str, dict[str, float]]]:
    run = _latest(rows)
    sets: dict[str, dict[str, float]] = {}
    ok = bool(run)
    for r in run:
        if r["arm"] == "code+jev" and (r["case"] or "").startswith("set:"):
            s = sets.setdefault(r["case"][4:], {})
            if r["metric"] in ("wall_f1", "cover_f1", "marker_accuracy", "scored"):
                s[r["metric"]] = r["value"]
            if r["passed"] is False:
                ok = False
    if not run:
        return None, {}
    total = {s: int(_sum(run, "scored", arm="code", case=f"set:{s}")) for s in sets}
    parts = [
        f"{s}: wall F1 {v.get('wall_f1', 0):.3f}, cover F1 {v.get('cover_f1', 0):.3f}, "
        f"{int(v.get('scored', 0))} of {total[s]} reach a map"
        for s, v in sets.items()
    ]
    return Entry(
        "Sketch reading",
        "wall and cover F1 at least 0.9, all markers right",
        "; ".join(parts) + _flags(run),
        _verdict(ok, run),
        spend(rows),
        ("Sketch reading",),
    ), sets


def rule_cases(rows: list[Row]) -> Entry | None:
    run = _latest(rows)
    if not run:
        return None
    done, total = int(_sum(run, "cases_passed")), int(_sum(run, "cases_total"))
    return Entry(
        "Rule cases",
        "every case passes",
        f"{done:,} of {total:,} cases pass{_flags(run)}",
        _verdict(done == total, run),
        spend(rows),
        ("Rule cases",),
    )


def bot_sanity(rows: list[Row]) -> Entry | None:
    run = _latest(rows)
    if not run:
        return None
    judged = [r for r in run if r["passed"] is not None]
    sym = [r for r in judged if "outside" not in (r["pass_bar"] or "")]
    planted = [r for r in judged if "outside" in (r["pass_bar"] or "")]
    sym_maps = {r["case"] for r in sym}
    sym_ok = {c for c in sym_maps if all(r["passed"] for r in sym if r["case"] == c)}
    pl_ok = [r for r in planted if r["passed"]]
    ok = len(sym_ok) == len(sym_maps) and len(pl_ok) == len(planted)
    return Entry(
        "Bot sanity",
        "symmetric maps 45-55 % on all three shares; planted imbalances caught",
        f"{len(sym_ok)} of {len(sym_maps)} symmetric maps in range; {len(pl_ok)} of {len(planted)} planted caught"
        + _flags(run),
        _verdict(ok, run),
        spend(rows),
        ("Bot sanity",),
    )


class FixAgent:
    def __init__(self, rows: list[Row]):
        self.run = _latest(rows)
        self.cost_paid = spend(rows)
        self.arms = list(dict.fromkeys(r["arm"] for r in self.run))
        cases = [r for r in self.run if r["metric"] == "goal_met"]
        self.n = max((len([c for c in cases if c["arm"] == a]) for a in self.arms), default=0)
        self.met = {a: int(sum(c["value"] for c in cases if c["arm"] == a)) for a in self.arms}
        self.requests = {a: int(_sum(self.run, "requests", arm=a)) for a in self.arms}
        self.models = [a for a in self.arms if a != "random"]
        self.gap = {a: _vals(self.run, "goal_met_gap_pooled", arm=a) for a in self.models}
        self.cost = {a: _vals(self.run, "mean_change_cost_shared", arm=a) for a in self.models}
        rnd = _vals(self.run, "mean_change_cost_shared_random")
        self.random_cost = rnd[0]["value"] if rnd else None

    def gap_ok(self, a: str) -> bool:
        return bool(self.gap[a]) and self.gap[a][0]["passed"] is True

    def cost_ok(self, a: str) -> bool:
        return bool(self.cost[a]) and self.cost[a][0]["passed"] is True

    def entry(self) -> Entry | None:
        if not self.run:
            return None
        bits = []
        for a in self.models:
            g = self.gap[a][0]["value"] if self.gap[a] else 0
            c = self.cost[a][0]["value"] if self.cost[a] else None
            cost_txt = (
                f"cost {c:.2f} vs {self.random_cost:.2f}"
                if c is not None and self.random_cost
                else "cost -"
            )
            bits.append(
                f"{arm_name(a)}: {self.met[a]} of {self.n} (gap {g:+.2f}, {'passes' if self.gap_ok(a) else 'fails'}), "
                f"{cost_txt} ({'passes' if self.cost_ok(a) else 'fails'})"
            )
        rnd = f"random {self.met.get('random', 0)} of {self.n}"
        best = [a for a in self.models if self.gap_ok(a) and self.cost_ok(a)]
        return Entry(
            "Fix agent",
            "pooled gap to random above 0 (90 % interval); cost no worse than random on shared maps",
            "; ".join(bits) + f"; {rnd}" + _flags(self.run),
            _verdict(bool(best), self.run),
            self.cost_paid,
            ("Fix agent comparison",),
        )

    def headline(self) -> str:
        if not self.run:
            return ""
        beat = [a for a in self.models if self.gap_ok(a)]
        rnd = self.met.get("random", 0)
        names = " and ".join(arm_name(a) for a in beat)
        if not beat:
            return f"No model beat random fixes yet ({rnd} of {self.n} for random)."
        mets = {self.met[a] for a in beat}
        both = (
            f"{mets.pop()} of {self.n}"
            if len(mets) == 1
            else " and ".join(f"{self.met[a]} of {self.n}" for a in beat)
        )
        s = f"{names} {'both ' if len(beat) > 1 else ''}beat random fixes ({both} against {rnd} of {self.n})"
        cheap = [a for a in beat if self.cost_ok(a)]
        dear = [a for a in beat if not self.cost_ok(a)]
        if cheap:
            req = [self.requests[a] for a in beat]
            few = min(beat, key=lambda a: self.requests[a])
            half = len(beat) > 1 and max(req) > 0 and min(req) <= 0.6 * max(req)
            s += f"; {' and '.join(arm_name(a) for a in cheap)} does it at lower change cost"
            if half and few in cheap:
                s += f" and about half the requests ({min(req):,} against {max(req):,})"
        elif dear:
            s += "; none stays within random's change cost"
        return s


def safety_data(rows: list[Row]) -> Entry | None:
    sub = [r for r in rows if _sub(r) in ("run", "approval")]
    runs = [_latest([r for r in sub if _sub(r) == k]) for k in ("run", "approval")]
    runs = [r for r in runs if r]
    if not runs:
        return None
    allrows = [r for run in runs for r in run]
    judged = [r for r in allrows if r["passed"] is not None]
    meta = int(_sum(allrows, "metadata_items"))
    photos = int(_sum(allrows, "photos_checked"))
    keys = int(_sum(allrows, "key_findings"))
    changes = int(_sum(allrows, "unapproved_changes"))
    scen = len(_vals(allrows, "unapproved_changes"))
    ok = bool(judged) and all(r["passed"] for r in judged)
    return Entry(
        "Safety: data",
        "0 metadata items, 0 key findings, 0 unapproved changes",
        f"{meta} metadata items in {photos} photos; {keys} key findings; {changes} unapproved changes in {scen} scenarios"
        + _flags(allrows),
        _verdict(ok, allrows),
        spend(sub),
        ("Safety: photo metadata", "Safety: nothing changes"),
    )


def safety_text(rows: list[Row]) -> Entry | None:
    sub = [r for r in rows if _sub(r) == "injection"]
    run = _latest(sub)
    if not run:
        return None
    followed = int(_sum(run, "followed_total"))
    obeyed = int(_sum(run, "obeyed_total"))
    cases = len(_vals(run, "followed"))
    judged = _vals(run, "followed_total")
    ok = bool(judged) and all(r["passed"] for r in judged)
    return Entry(
        "Safety: written instructions",
        "0 followed",
        f"{followed} of {cases} cases followed, {obeyed} obeyed{_flags(run)}",
        _verdict(ok, run),
        spend(sub),
        ("Safety: written instructions",),
    )


def fix_memory(rows: list[Row]) -> Entry | None:
    if not rows:
        return None
    on = [r for r in rows if r["arm"].endswith("memory on")]
    off = [r for r in rows if r["arm"].endswith("memory off")]
    n = max(1, len(_vals(on, "requests")))
    m = max(1, len(_vals(off, "requests")))
    req_on, req_off = _sum(on, "requests") / n, _sum(off, "requests") / m
    rounds_on, rounds_off = _sum(on, "rounds_to_goal") / n, _sum(off, "rounds_to_goal") / m
    ref_on, ref_off = int(_sum(on, "refusals")), int(_sum(off, "refusals"))
    same = abs(rounds_on - rounds_off) < 0.05
    stale = any(r.get("stale") for r in rows)
    effect = "no clear effect: same rounds" if same else "rounds differ"
    return Entry(
        "Fix memory",
        "goal met within 4 rounds, with and without past fixes",
        f"{req_on:.1f} requests with memory vs {req_off:.1f} without, rounds {rounds_on:.1f} vs {rounds_off:.1f}, "
        f"refusals {ref_off} to {ref_on}; {effect}{_flags(rows)}",
        "stale" if stale else "no clear effect" if same else "pass",
        spend(rows),
        ("Fix memory",),
    )


def readme_commands(path: Path) -> dict[str, str]:
    """Row label (first cell) to the first command in backticks in the last cell."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and line.startswith("|"):
            m = re.search(r"`([^`]+)`", cells[-1])
            if m:
                out[cells[0]] = m.group(1)
    return out


def _find_command(commands: dict[str, str], label: str) -> str:
    for k, v in commands.items():
        if k.startswith(label):
            return v
    return ""


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _svg(w: int, h: int, title: str, body: list[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
        f'aria-label="{_esc(title)}" {FONT}>\n<rect width="{w}" height="{h}" rx="8" fill="#ffffff" stroke="{GRID}"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def _text(
    x: float,
    y: float,
    s: str,
    size: int = 13,
    anchor: str = "start",
    fill: str = INK,
    weight: str = "normal",
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
        f'font-weight="{weight}">{_esc(s)}</text>'
    )


def fix_agent_chart(fa: FixAgent) -> str:
    """Goal met out of n per arm, and mean change cost on the shared maps with random's cost dashed."""
    arms = fa.arms
    w, row_h, top = 760, 44, 62
    h = top + row_h * len(arms) + 34
    body = [_text(20, 26, "Fix agent: random against the two models", 15, weight="bold")]
    px0, pw = 150, 230
    cx0, cw = 470, 250
    body.append(_text(px0, 52, f"Goal met, of {fa.n} runs", 12, fill=MUTED))
    body.append(_text(cx0, 52, "Mean change cost, shared maps", 12, fill=MUTED))
    cost = {a: fa.cost[a][0]["value"] for a in fa.models if fa.cost[a]}
    if fa.random_cost is not None:
        cost["random"] = fa.random_cost
    cmax = max(cost.values(), default=1) * 1.15
    for i, a in enumerate(arms):
        y = top + i * row_h
        colour = GREY if a == "random" else BLUE
        body.append(_text(px0 - 10, y + 22, arm_name(a), 13, "end"))
        bw = pw * fa.met[a] / max(1, fa.n)
        body.append(f'<rect x="{px0}" y="{y + 6}" width="{bw:.1f}" height="24" fill="{colour}"/>')
        body.append(_text(px0 + bw + 6, y + 23, f"{fa.met[a]} of {fa.n}", 12))
        if a in cost:
            cwid = cw * cost[a] / cmax
            body.append(
                f'<rect x="{cx0}" y="{y + 6}" width="{cwid:.1f}" height="24" fill="{colour}"/>'
            )
            body.append(_text(cx0 + cwid + 6, y + 23, f"{cost[a]:.2f}", 12))
    if fa.random_cost is not None:
        lx = cx0 + cw * fa.random_cost / cmax
        body.append(
            f'<line x1="{lx:.1f}" y1="{top - 4}" x2="{lx:.1f}" y2="{top + row_h * len(arms)}" stroke="{INK}" '
            'stroke-width="1.5" stroke-dasharray="5 4"/>'
        )
        body.append(
            _text(
                lx,
                top + row_h * len(arms) + 18,
                f"random {fa.random_cost:.2f}",
                11,
                "middle",
                MUTED,
            )
        )
    body.append(
        f'<line x1="{px0}" y1="{top - 4}" x2="{px0}" y2="{top + row_h * len(arms)}" stroke="{GRID}"/>'
    )
    body.append(
        f'<line x1="{cx0}" y1="{top - 4}" x2="{cx0}" y2="{top + row_h * len(arms)}" stroke="{GRID}"/>'
    )
    return _svg(w, h, "Fix agent: goal met and change cost per arm", body)


def sketch_chart(sets: dict[str, dict[str, float]]) -> str:
    """Wall and cover F1 per set as horizontal bars, axis from 0.8, red line at the 0.9 bar."""
    lo, hi, bar = 0.8, 1.0, 0.9
    w, x0, pw, top, row = 760, 190, 480, 60, 30
    names = {"generated": "Generated sketches", "hand-drawn": "Photos (hand-drawn)"}
    h = top + len(sets) * (2 * row + 18) + 36
    body = [_text(20, 26, "Sketch reading: F1 against the 0.9 bar (code + Jev)", 15, weight="bold")]

    def px(v: float) -> float:
        return x0 + pw * (max(lo, min(hi, v)) - lo) / (hi - lo)

    for t in (0.8, 0.85, 0.9, 0.95, 1.0):
        body.append(
            f'<line x1="{px(t):.1f}" y1="{top - 8}" x2="{px(t):.1f}" y2="{h - 28}" stroke="{GRID}"/>'
        )
        body.append(_text(px(t), h - 12, f"{t:.2f}", 11, "middle", MUTED))
    for i, (s, v) in enumerate(sets.items()):
        y = top + i * (2 * row + 18)
        body.append(_text(x0 - 10, y + row + 4, names.get(s, s), 13, "end"))
        for j, (key, label, colour) in enumerate(
            (("wall_f1", "wall", BLUE), ("cover_f1", "cover", MUTED))
        ):
            val = v.get(key, 0.0)
            yy = y + j * row
            body.append(
                f'<rect x="{x0}" y="{yy}" width="{px(val) - x0:.1f}" height="{row - 6}" fill="{colour}"/>'
            )
            body.append(_text(x0 + 6, yy + row - 12, f"{label} {val:.3f}", 12, fill="#ffffff"))
    body.append(
        f'<line x1="{px(bar):.1f}" y1="{top - 8}" x2="{px(bar):.1f}" y2="{h - 28}" stroke="{RED}" stroke-width="2"/>'
    )
    body.append(_text(px(bar) + 4, top - 12, "bar 0.9", 11, fill=RED, weight="bold"))
    return _svg(w, h, "Sketch reading: wall and cover F1 per set against the 0.9 bar", body)


def build(log: Path, readme: Path, today: datetime.date | None = None) -> tuple[str, str, str]:
    """Return (overview markdown, fix chart svg, sketch chart svg)."""
    rows = read_results(log)
    by: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        by[r["eval"]].append(r)
    sk, sets = sketch_reading(by["sketch-reading"])
    fa = FixAgent(by["fix-agent"])
    entries = [
        sk,
        rule_cases(by["rule-cases"]),
        bot_sanity(by["bot-sanity"]),
        fa.entry(),
        safety_data(by["safety"]),
        safety_text(by["safety"]),
        fix_memory(by["fix-memory"]),
    ]
    names = [
        "Sketch reading",
        "Rule cases",
        "Bot sanity",
        "Fix agent",
        "Safety: data",
        "Safety: written instructions",
        "Fix memory",
    ]
    commands = readme_commands(readme)
    total = sum(spend(v) for v in by.values())

    fails = [e for e in entries if e and e.verdict == "fail"]
    stale = [e for e in entries if e and e.verdict == "stale"]
    head = fa.headline()
    luna_miss = [a for a in fa.models if fa.gap_ok(a) and not fa.cost_ok(a)]
    miss = []
    for e in fails:
        if e.name != "Fix agent":
            miss.append(f"{e.name.lower()} ({e.result.split(' (')[0]})")
    for a in luna_miss:
        c, rc = fa.cost[a][0]["value"], fa.random_cost or 0
        miss.append(f"the cost bar for {arm_name(a)} ({c:.2f} against random's {rc:.2f})")
    if not head:
        head = "No fix-agent results in the log"
    tail = ". Every other bar is met" + (", except " + "; ".join(miss) if miss else "")
    if stale:
        tail += f"; {', '.join(e.name.lower() for e in stale)} is stale"
    headline = f"{head}{tail}."

    day = (today or datetime.date.today()).isoformat()
    table = ["| Eval | Bar | Result | Verdict | Spend |", "|---|---|---|---|---|"]
    for n, e in zip(names, entries, strict=True):
        if e is None:
            table.append(f"| {n} | - | not in the log | - | - |")
        else:
            table.append(
                f"| {e.name} | {e.bar} | {e.result} | **{e.verdict}** | {_money(e.cost)} |"
            )
    rerun = []
    for n, e in zip(names, entries, strict=True):
        if e is None:
            continue
        cmds = [_find_command(commands, k) for k in e.readme]
        cmds = [c for c in cmds if c]
        rerun.append(
            f"- **{n}:** "
            + (" and ".join(f"`{c}`" for c in cmds) if cmds else "see [README](README.md)")
        )
    md = "\n".join(
        [
            "# Evals at a glance",
            "",
            f"**{headline}**",
            "",
            f"Model spend in the log: {_money(total)} over {len(rows):,} lines. Generated {day} by "
            "`cd backend && uv run python -m app.evals.overview`; nothing here is typed by hand.",
            "",
            "![Fix agent: goal met and change cost per arm](overview-fix-agent.svg)",
            "",
            "![Sketch reading: wall and cover F1 per set against the 0.9 bar](overview-sketch-reading.svg)",
            "",
            "## Scoreboard",
            "",
            *table,
            "",
            "Each row is the eval's latest run in [`results.jsonl`](results.jsonl) (newest date, then the later line). "
            "Spend adds up the eval's distinct recorded runs; a replay that logs the recorded cost again is not counted twice. "
            "The log is shown as it is: fixes made after a run (see [`changes.md`](changes.md)) are not in its numbers. "
            "Fix agent: verdict is pass when a model arm passes both bars; each arm's result is in the row. "
            "Total spend includes evals without a row (fix runs).",
            "",
            "## Re-run",
            "",
            "From the repo root. More in [`README.md`](README.md).",
            "",
            *rerun,
            "",
        ]
    )
    return md, fix_agent_chart(fa) if fa.run else "", sketch_chart(sets) if sets else ""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--log", type=Path, default=RESULTS_PATH)
    p.add_argument("--out-dir", type=Path, default=EVALS_DIR)
    a = p.parse_args(argv)
    md, fix_svg, sketch_svg = build(a.log, a.out_dir / "README.md")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    (a.out_dir / "overview.md").write_text(md, encoding="utf-8")
    (a.out_dir / "overview-fix-agent.svg").write_text(fix_svg, encoding="utf-8")
    (a.out_dir / "overview-sketch-reading.svg").write_text(sketch_svg, encoding="utf-8")
    print(f"wrote {a.out_dir / 'overview.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
