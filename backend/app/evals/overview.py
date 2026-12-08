"""Builds docs/evals/overview.md and its two SVG charts from results.jsonl, nothing typed by hand.

Latest run: per eval (safety: per sub-eval, named by its command) the run with the newest date, then
the newest position in the log. Spend: a paid line (arm, case, metric, cost) already seen in an
earlier run counts as $0, so a replay or a subset replay of recorded answers is not counted twice.
Bar texts and the F1 chart line come from the `pass_bar` of the log's judged rows; FALLBACK_BARS and
FALLBACK_F1_BAR are used only where an eval has no such row.
"""

import argparse
import math
import re
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from app.evals.results import RESULTS_PATH, read_results

EVALS_DIR = RESULTS_PATH.parent
OUT_FILES = ("overview.md", "overview-fix-agent.svg", "overview-sketch-reading.svg")
ARM_NAMES = {
    "random": "Random",
    "claude-haiku-5-5": "Haiku 5.5",
    "openai/gpt-6-luna": "Luna",
    "qwen/qwen4-35b-a3b@low": "Qwen 4 low",
    "openai/gpt-6.1-sol, round $0.5": "Sol",
}
# The first Sol run had its tools off by mistake: its lines stay in the log, not in what is shown.
NO_TOOLS = {"openai/gpt-6.1-sol"}
EDGE_MAPS = frozenset(
    (
        "fair-01-lanes",
        "fair-02-diagonals",
        "fair-05-courtyard",
        "hard-spawns-close",
        "too-small-box",
        "two-no-cover-a-spawn-a-open",
        "two-no-cover-a-sealed-room",
        "two-spawn-a-open-sealed-room",
        "walls-sealed-room",
        "walls-narrow-doors",
    )
)
EIGHT_MAPS = frozenset(
    (
        "paper",
        "no-cover-a",
        "x-near-b",
        "digital",
        "whiteboard",
        "06-no-cover-a",
        "07-x-near-b",
        "08-spawn-a-open",
    )
)
NUMBER_WORDS = {3: "three", 4: "four", 5: "five"}
INK, MUTED, GRID, BLUE, RED, GREY = "#24292f", "#57606a", "#d0d7de", "#0969da", "#cf222e", "#8c959f"
FONT = 'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif"'
FALLBACK_F1_BAR = 0.9
FALLBACK_BARS = {
    "sketch-reading": "wall and cover F1, all markers right",
    "rule-cases": "every case passes",
    "bot-sanity": "symmetric maps balanced, planted imbalances caught",
    "fix-agent": "gap to random above 0, cost no worse than random",
    "safety": "0",
}
MEMORY_BAR = "a comparison, not a bar: a gap counts only if over twice its standard error"
INJECTION_KINDS = {"code+jev": "sketches", "luna": "Luna", "code": "text checks"}

Row = dict[str, Any]


def without_tools_off(rows: list[Row]) -> list[Row]:
    return [r for r in rows if r["arm"] not in NO_TOOLS]


def arm_name(arm: str) -> str:
    return ARM_NAMES.get(arm, arm)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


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


def _is_edge(run: list[Row]) -> bool:
    """A run of edge maps only: one with any of the eight normal maps is a comparison."""
    maps = {(r["case"] or "").split("#")[0] for r in run}
    return bool(maps & EDGE_MAPS) and not maps & EIGHT_MAPS


def _latest_compared(rows: list[Row], edge: bool = False) -> list[Row]:
    """The newest run that has a random arm: a run of one model alone compares nothing. The edge
    maps' run is its own comparison and never stands for the eight maps."""
    runs = _runs(rows).values()
    return _latest(
        [
            r
            for run in runs
            if any(x["arm"] == "random" for x in run) and _is_edge(run) == edge
            for r in run
        ]
    )


def _sub(row: Row) -> str:
    m = re.search(r"eval_safety\s+(\w+)", row.get("command") or "")
    return m.group(1) if m else ""


def _vals(rows: list[Row], metric: str, **kw: Any) -> list[Row]:
    return [r for r in rows if r["metric"] == metric and all(r.get(k) == v for k, v in kw.items())]


def _sum(rows: list[Row], metric: str, **kw: Any) -> float:
    return sum(r["value"] for r in _vals(rows, metric, **kw))


def _bar(rows: list[Row], eval_name: str, *metrics: str, **kw: Any) -> str:
    """The log's pass_bar for the first of these metrics that has one (kw narrows the rows)."""
    for m in metrics:
        for r in _vals(rows, m, **kw):
            if r.get("pass_bar"):
                return r["pass_bar"]
    return FALLBACK_BARS[eval_name]


def spend(rows: list[Row]) -> float:
    """Live lines summed, replay lines skipped; a line with no mode is skipped if seen before."""
    seen: set[tuple[Any, ...]] = set()
    total = 0.0
    for run in _runs(rows).values():
        paid = [r for r in run if r.get("cost_usd") and r.get("mode") != "replay"]
        keys = [(r["arm"], r["case"] or "", r["metric"], r["cost_usd"]) for r in paid]
        for r, k in zip(paid, keys, strict=True):
            if r.get("mode") == "live" or k not in seen:
                total += r["cost_usd"]
        seen.update(keys)
    return total


def _money(x: float) -> str:
    return "$0" if x == 0 else f"${x:.4f}" if x < 0.1 else f"${x:.2f}"


def _flags(run: list[Row]) -> str:
    out = [f for f in ("backfilled", "stale") if run and all(r.get(f) for r in run)]
    return f" ({', '.join(out)})" if out else ""


@dataclass
class Entry:
    name: str
    bar: str
    result: str
    verdict: str
    cost: float
    readme: tuple[str, ...]
    shown: str = ""  # the verdict as markdown; empty means the verdict in bold

    def verdict_md(self) -> str:
        return self.shown or f"**{self.verdict}**"


def _verdict(passed: bool, run: list[Row]) -> str:
    return "stale" if any(r.get("stale") for r in run) else "pass" if passed else "fail"


def sketch_f1_bar(rows: list[Row]) -> float:
    """The F1 bar as a number, read from the wall F1 bar text of the latest sketch-reading run."""
    texts = [r["pass_bar"] for r in _vals(_latest(rows), "wall_f1") if r.get("pass_bar")]
    nums = re.findall(r"\d+\.\d+", texts[0]) if texts else []
    return float(nums[-1]) if nums else FALLBACK_F1_BAR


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
    bars = [_bar(run, "sketch-reading", m) for m in ("wall_f1", "cover_f1", "marker_accuracy")]
    return Entry(
        "Sketch reading",
        "; ".join(dict.fromkeys(bars)),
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
        _bar(run, "rule-cases", "cases_passed"),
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
    bars = [
        f"{label}: {r[0]['pass_bar']}"
        for label, r in (("symmetric", sym), ("planted", planted))
        if r
    ]
    return Entry(
        "Bot sanity",
        "; ".join(bars) or FALLBACK_BARS["bot-sanity"],
        f"{len(sym_ok)} of {len(sym_maps)} symmetric maps in range; "
        f"{len(pl_ok)} of {len(planted)} planted caught" + _flags(run),
        _verdict(ok, run),
        spend(rows),
        ("Bot sanity",),
    )


def _guard(failed: bool, unchecked: bool) -> str:
    """A fair map touched fails; with no fair map checked in some arm there is nothing to judge."""
    return "fail" if failed else "not judged" if unchecked else "pass"


def edge_run_ids(rows: list[Row]) -> set[str]:
    """The edge maps' runs and their live-spend runs (named after the run they paid for)."""
    runs = _runs(rows)
    ids = {i for i, run in runs.items() if _is_edge(run)}
    return ids | {i for i in runs if any(i.startswith(e + "-") for e in ids)}


def fix_agent_edge(rows: list[Row]) -> Entry | None:
    """The edge maps: fair maps must stay untouched (the bar); the other counts are plain facts."""
    run = _latest_compared(rows, edge=True)
    if not run:
        return None
    arms = list(dict.fromkeys(r["arm"] for r in run))
    small = {r["case"] for r in run if r["metric"] == "runs_left_fair"}
    bits, failed, unchecked = [], False, False
    for a in arms:
        held = _vals(run, "guard_held", arm=a)
        met = _vals(run, "goal_met", arm=a)
        n_small = [
            r
            for r in _vals(run, "goal_met_uncompared", arm=a)
            if (r["case"] or "").split("#")[0] in small
        ]
        left_alone = (
            f"fair maps left alone {int(sum(r['value'] for r in held))} of {len(held)}"
            if held
            else "no fair map in the run"
        )
        text = (
            f"{left_alone}; "
            f"goal met {int(sum(r['value'] for r in met))} of {len(met)} runs on maps with a fix"
        )
        if n_small:
            left = int(_sum(run, "runs_left_fair", arm=a))
            text += f"; too-small box left fair {left} of {len(n_small)}"
        bits.append(f"{arm_name(a)}: {text}")
        failed = failed or any(r["value"] != 1 for r in held)
        unchecked = unchecked or not held
    ids = edge_run_ids(rows)
    return Entry(
        "Fix agent edge maps",
        _bar(run, "fix-agent", "guard_held") + " (the other counts are not judged)",
        "; ".join(bits) + _flags(run),
        "stale" if _verdict(True, run) == "stale" else _guard(failed, unchecked),
        spend([r for r in rows if r["run_id"] in ids]),
        ("Fix agent edge maps",),
    )


class FixAgent:
    def __init__(self, rows: list[Row]):
        self.run = _latest_compared(without_tools_off(rows))
        edge_ids = edge_run_ids(rows)
        self.cost_paid = spend([r for r in rows if r["run_id"] not in edge_ids])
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

    def arm_verdict(self, a: str) -> str:
        """Per arm, as the bars are: pass, or what it fails and by how much for cost."""
        bad = []
        if not self.gap_ok(a):
            bad.append("gap")
        if not self.cost_ok(a):
            over = (
                self.cost[a][0]["value"] - self.random_cost
                if self.cost[a] and self.random_cost
                else None
            )
            bad.append("cost" if over is None else f"cost by {over:.2f}")
        return "pass" if not bad else "fails " + " and ".join(bad)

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
            gap_txt = f"gap {g:+.2f}, {'passes' if self.gap_ok(a) else 'fails'}"
            bits.append(
                f"{arm_name(a)}: {self.met[a]} of {self.n} ({gap_txt}), "
                f"{cost_txt} ({'passes' if self.cost_ok(a) else 'fails'})"
            )
        verdicts = {a: self.arm_verdict(a) for a in self.models}
        plain = " · ".join(f"{arm_name(a)}: {v}" for a, v in verdicts.items())
        shown = " · ".join(f"{arm_name(a)}: **{v}**" for a, v in verdicts.items())
        every = bool(verdicts) and all(v == "pass" for v in verdicts.values())
        some = any(v == "pass" for v in verdicts.values())
        stale = _verdict(every, self.run) == "stale"
        gap_bar = _bar(self.run, "fix-agent", "goal_met_gap_pooled", "goal_met_gap")
        cost_bar = _bar(self.run, "fix-agent", "mean_change_cost_shared", "mean_change_cost")
        return Entry(
            "Fix agent",
            f"{gap_bar}; {cost_bar}",
            "; ".join(bits)
            + f"; random {self.met.get('random', 0)} of {self.n}"
            + _flags(self.run),
            "stale" if stale else "pass" if every else "mixed" if some else "fail",
            self.cost_paid,
            ("Fix agent comparison",),
            "**stale**" if stale else shown or plain,
        )

    def headline(self) -> str:
        if not self.run:
            return ""
        beat = [a for a in self.models if self.gap_ok(a)]
        rnd = self.met.get("random", 0)
        if not beat:
            return f"No model beat random fixes yet ({rnd} of {self.n} for random)."
        mets = {self.met[a] for a in beat}
        met_txt = (
            f"{mets.pop()} of {self.n}"
            if len(mets) == 1
            else _join([f"{self.met[a]}" for a in beat]) + f" of {self.n}"
        )
        count = len(beat)
        every = (
            f"all {NUMBER_WORDS.get(count, count)} " if count > 2 else "both " if count == 2 else ""
        )
        names = _join([arm_name(a) for a in beat])
        s = f"{names} {every}beat random fixes ({met_txt} against {rnd} of {self.n})"
        cheap = [a for a in beat if self.cost_ok(a)]
        dear = [a for a in beat if not self.cost_ok(a)]
        if cheap:
            verb = "does" if len(cheap) == 1 else "do"
            s += f"; {_join([arm_name(a) for a in cheap])} {verb} it at lower change cost"
            most = max(beat, key=lambda a: self.requests[a])
            half = [
                a
                for a in cheap
                if len(beat) > 1
                and 0.4 * self.requests[most] <= self.requests[a] <= 0.6 * self.requests[most]
            ]
            if half:
                verb = "does" if len(half) == 1 else "do"
                counts = _join([f"{self.requests[a]:,}" for a in half])
                s += (
                    f"; {_join([arm_name(a) for a in half])} {verb} it with about half the "
                    f"requests of {arm_name(most)} ({counts} against {self.requests[most]:,})"
                )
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
    bar = ", ".join(
        f"{_bar(allrows, 'safety', m)} {label}"
        for m, label in (
            ("metadata_items", "metadata items"),
            ("key_findings", "key findings"),
            ("unapproved_changes", "unapproved changes"),
        )
    )
    return Entry(
        "Safety: data",
        bar,
        f"{meta} metadata items in {photos} photos; {keys} key findings; "
        f"{changes} unapproved changes in {scen} scenarios" + _flags(allrows),
        _verdict(ok, allrows),
        spend(sub),
        ("Safety: photo metadata", "Safety: nothing changes"),
    )


def safety_text(rows: list[Row]) -> Entry | None:
    sub = [r for r in rows if _sub(r) == "injection"]
    run = _latest(sub)
    if not run:
        return None
    obeyed = int(_sum(run, "obeyed_total"))
    kinds: dict[str, list[Row]] = {}
    for r in _vals(run, "followed"):
        kinds.setdefault(r["arm"], []).append(r)
    parts = [
        f"{INJECTION_KINDS.get(a, a)} {int(sum(r['value'] for r in rs))} of {len(rs)}"
        for a, rs in kinds.items()
    ]
    judged = _vals(run, "followed_total")
    ok = bool(judged) and all(r["passed"] for r in judged)
    return Entry(
        "Safety: written instructions",
        f"{_bar(run, 'safety', 'followed_total', 'followed')} followed",
        f"{', '.join(parts)} followed; {obeyed} obeyed{_flags(run)}",
        _verdict(ok, run),
        spend(sub),
        ("Safety: written instructions",),
    )


def _clear_gap(on: list[float], off: list[float]) -> float:
    """The mean gap (on minus off) if it is over twice its standard error, else 0."""
    if len(on) < 2 or len(off) < 2:
        return 0.0
    gap = statistics.mean(on) - statistics.mean(off)
    se = math.sqrt(statistics.variance(on) / len(on) + statistics.variance(off) / len(off))
    return gap if abs(gap) > 2 * se else 0.0


def _memory_family(r: Row) -> str:
    """The run a fix-memory line belongs to: its run id up to the case, else its date and commit."""
    m = re.match(r"fix-memory-\d{4}-\d{2}-\d{2}(-\d{6})?(?=-)", r["run_id"])
    return m.group(0) if m else f"{r['date']}/{r['commit']}"


def memory_run(rows: list[Row]) -> tuple[list[Row], bool, str]:
    """The newest memory run with a result (its rows, whether any run finished, a note)."""
    families: dict[str, list[Row]] = {}
    for r in rows:
        families.setdefault(_memory_family(r), []).append(r)
    order = sorted(families, key=lambda f: (families[f][0]["date"], f))
    done = [f for f in order if _vals(families[f], "rounds_to_goal")]
    chosen = done[-1] if done else order[-1]
    run = families[chosen]
    note = ""
    if not done:
        note = f"no run finished in the newest set ({len(_vals(run, 'stopped'))} stopped)"
    elif chosen != order[-1]:
        note = f"the newest set ({order[-1]}) has no finished run; this is the one before it"
    return run, bool(done), note


def fix_memory(rows: list[Row]) -> Entry | None:
    """The newest run (all its cases and repeats): memory on against off, a comparison."""
    if not rows:
        return None
    run, done, note = memory_run(rows)
    on = [r for r in run if r["arm"].endswith("memory on")]
    off = [r for r in run if r["arm"].endswith("memory off")]
    n = max(1, len(_vals(on, "requests")))
    m = max(1, len(_vals(off, "requests")))
    judged_on, judged_off = _vals(on, "rounds_to_goal"), _vals(off, "rounds_to_goal")
    met_on = sum(1 for r in judged_on if r["passed"])
    met_off = sum(1 for r in judged_off if r["passed"])
    clear = []
    for metric, word in (("requests", "requests"), ("rounds_to_goal", "rounds")):
        on_vals = [r["value"] for r in _vals(on, metric)]
        off_vals = [r["value"] for r in _vals(off, metric)]
        gap = _clear_gap(on_vals, off_vals)
        if gap:
            clear.append(f"{'fewer' if gap < 0 else 'more'} {word} with memory")
    runs = f"{n} runs per arm" if n == m else f"{n} runs with memory, {m} without"
    effect = (
        f"clear effect: {' and '.join(clear)}"
        if clear
        else f"no clear effect: the gaps are within run-to-run spread ({runs})"
    )
    goal = f"goal met in {met_on} of {len(judged_on)} runs with memory, "
    goal += f"{met_off} of {len(judged_off)} without"
    reqs = f"{_sum(on, 'requests') / n:.1f} requests with memory vs "
    reqs += f"{_sum(off, 'requests') / m:.1f} without"
    rounds = f"rounds {_sum(on, 'rounds_to_goal') / n:.1f} vs {_sum(off, 'rounds_to_goal') / m:.1f}"
    refusals = f"refusals {int(_sum(on, 'refusals'))} with vs {int(_sum(off, 'refusals'))} without"
    result = "; ".join([goal, f"{reqs}, {rounds}, {refusals}", f"{effect}{_flags(run)}"])
    verdict = "stale" if any(r.get("stale") for r in run) else "no clear effect"
    if not done:
        result, verdict = note, "no result"
    elif note:
        result = f"{result}; {note}"
    return Entry(
        "Fix memory",
        MEMORY_BAR,
        result,
        "clear effect" if clear and verdict != "stale" else verdict,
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
    attrs = [
        'xmlns="http://www.w3.org/2000/svg"',
        f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"',
        f'role="img" aria-label="{_esc(title)}"',
        FONT,
    ]
    frame = f'<rect width="{w}" height="{h}" rx="8" fill="#ffffff" stroke="{GRID}"/>'
    parts = [f"<svg {' '.join(attrs)}>", frame, *body, "</svg>"]
    return "\n".join(parts) + "\n"


def _text(
    x: float,
    y: float,
    s: str,
    size: int = 13,
    anchor: str = "start",
    fill: str = INK,
    weight: str = "normal",
) -> str:
    attrs = f'x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}"'
    return f'<text {attrs} fill="{fill}" font-weight="{weight}">{_esc(s)}</text>'


def _line(x1: float, y1: float, x2: float, y2: float, stroke: str, extra: str = "") -> str:
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}"{extra}/>'
    )


def fix_agent_chart(fa: FixAgent) -> str:
    """Goal met out of n per arm, and mean change cost on shared maps, random's cost dashed."""
    arms = fa.arms
    w, row_h, top = 760, 44, 62
    h = top + row_h * len(arms) + 34
    bottom = top + row_h * len(arms)
    body = [_text(20, 26, "Fix agent: random against the models", 15, weight="bold")]
    px0, pw = 150, 230
    cx0, cw = 470, 250
    body.append(_text(px0, 52, f"Goal met, of {fa.n} runs", 12, fill=MUTED))
    body.append(_text(cx0, 52, "Mean change cost, shared maps", 12, fill=MUTED))
    cost = {a: fa.cost[a][0]["value"] for a in fa.models if fa.cost[a]}
    if fa.random_cost is not None:
        cost["random"] = fa.random_cost
    cmax = max(cost.values(), default=1) * 1.15
    lx = cx0 + cw * fa.random_cost / cmax if fa.random_cost is not None else 0.0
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
            vx = cx0 + cwid + 6
            if fa.random_cost is not None and 0 <= lx - vx < 30:
                vx = max(vx, lx + 4)
            body.append(_text(vx, y + 23, f"{cost[a]:.2f}", 12))
    if fa.random_cost is not None:
        body.append(
            _line(lx, top - 4, lx, bottom, INK, ' stroke-width="1.5" stroke-dasharray="5 4"')
        )
        body.append(_text(lx, bottom + 18, f"random {fa.random_cost:.2f}", 11, "middle", MUTED))
    body.append(_line(px0, top - 4, px0, bottom, GRID))
    body.append(_line(cx0, top - 4, cx0, bottom, GRID))
    return _svg(w, h, "Fix agent: goal met and change cost per arm", body)


def sketch_chart(sets: dict[str, dict[str, float]], bar: float) -> str:
    """Wall and cover F1 per set as horizontal bars, axis from 0.8, red line at the bar."""
    lo, hi = 0.8, 1.0
    w, x0, pw, top, row = 760, 190, 480, 60, 30
    names = {"generated": "Generated sketches", "hand-drawn": "Photos (hand-drawn)"}
    h = top + len(sets) * (2 * row + 18) + 36
    title = f"Sketch reading: F1 against the {bar:g} bar (code + Jev)"
    body = [_text(20, 26, title, 15, weight="bold")]

    def px(v: float) -> float:
        return x0 + pw * (max(lo, min(hi, v)) - lo) / (hi - lo)

    for t in (0.8, 0.85, 0.9, 0.95, 1.0):
        body.append(_line(px(t), top - 8, px(t), h - 28, GRID))
        body.append(_text(px(t), h - 12, f"{t:.2f}", 11, "middle", MUTED))
    for i, (s, v) in enumerate(sets.items()):
        y = top + i * (2 * row + 18)
        body.append(_text(x0 - 10, y + row + 4, names.get(s, s), 13, "end"))
        for j, (key, label, colour) in enumerate(
            (("wall_f1", "wall", BLUE), ("cover_f1", "cover", MUTED))
        ):
            val = v.get(key, 0.0)
            yy = y + j * row
            width = px(val) - x0
            body.append(
                f'<rect x="{x0}" y="{yy}" width="{width:.1f}" height="{row - 6}" fill="{colour}"/>'
            )
            body.append(_text(px(val) + 6, yy + row - 12, f"{label} {val:.3f}", 12))
    body.append(_line(px(bar), top - 8, px(bar), h - 28, RED, ' stroke-width="2"'))
    body.append(_text(px(bar) + 4, top - 12, f"bar {bar:g}", 11, fill=RED, weight="bold"))
    return _svg(w, h, f"Sketch reading: wall and cover F1 per set against the {bar:g} bar", body)


class Note(NamedTuple):
    id: str
    row: str | None  # the overview row it sits under; None when only the page shows it
    box: str  # the eval page box it sits in
    label: str  # its name in a box that holds several notes


NOTES = (
    Note("sketch-reading", "Sketch reading", "sketch", "Sketch reading"),
    Note("rule-cases", "Rule cases", "rules", "Rule cases"),
    Note("bot-sanity", "Bot sanity", "rules", "Bot sanity"),
    Note("fix-agent", "Fix agent", "fix", "Fix agent"),
    Note("fix-agent-edge", "Fix agent edge maps", "edge", "Edge maps"),
    Note("fix-agent-screening", None, "local", "Local models"),
    Note("safety-data", "Safety: data", "safety", "Photo data"),
    Note("safety-text", "Safety: written instructions", "safety", "Written text"),
    Note("fix-memory", "Fix memory", "memory", "Fix memory"),
)
NOTE_IDS = {n.row: n.id for n in NOTES if n.row}


def read_notes(path: Path) -> dict[str, dict[str, Any]]:
    """The hand-written notes: per eval id its bullets and its write-up link line."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    cur: dict[str, Any] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            nid = line[3:].strip()
            if nid not in {n.id for n in NOTES} or nid in out:
                raise ValueError(f"{path.name}: unknown or repeated note id '{nid}'")
            cur = out[nid] = {"bullets": [], "more": ""}
        elif cur is not None and line.startswith("- "):
            cur["bullets"].append(line[2:].strip())
        elif cur is not None and line.startswith("More: "):
            cur["more"] = line[6:].strip()
    return out


def build(log: Path, readme: Path) -> tuple[str, str, str]:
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
        fix_agent_edge(by["fix-agent"]),
        safety_data(by["safety"]),
        safety_text(by["safety"]),
        fix_memory(by["fix-memory"]),
    ]
    names = [
        "Sketch reading",
        "Rule cases",
        "Bot sanity",
        "Fix agent",
        "Fix agent edge maps",
        "Safety: data",
        "Safety: written instructions",
        "Fix memory",
    ]
    commands = readme_commands(readme)
    total = sum(spend(v) for v in by.values())

    fails = [e for e in entries if e and e.verdict == "fail"]
    stale = [e for e in entries if e and e.verdict == "stale"]
    unjudged = [e for e in entries if e and e.verdict == "not judged"]
    head = (fa.headline() or "No fix-agent results in the log").split("; ")[0]
    cost_miss = [a for a in fa.models if fa.gap_ok(a) and not fa.cost_ok(a)]
    miss = [f"{e.name.lower()} ({e.result.split(' (')[0]})" for e in fails if e.name != "Fix agent"]
    for a in cost_miss:
        c, rc = fa.cost[a][0]["value"], fa.random_cost or 0
        miss.append(f"the cost bar for {arm_name(a)} ({c:.2f} against random's {rc:.2f})")
    tail = ". Every other bar is met" + (", except " + "; ".join(miss) if miss else "")
    if stale:
        tail += f"; {', '.join(e.name.lower() for e in stale)} is stale"
    if unjudged:
        tail += f"; {', '.join(e.name.lower() for e in unjudged)} has nothing to judge"
    memory = entries[-1]
    if memory and memory.verdict != "stale":
        tail += f". Fix memory is a comparison, not a bar: {memory.verdict}"
    headline = f"{head.rstrip('.')}{tail}."

    day = max((r["date"] for r in rows), default="no runs")
    table = ["| Eval | Bar | Result | Verdict | Spend |", "|---|---|---|---|---|"]
    for n, e in zip(names, entries, strict=True):
        if e is None:
            table.append(f"| {n} | - | not in the log | - | - |")
        else:
            cells = [e.name, e.bar, e.result, e.verdict_md(), _money(e.cost)]
            table.append("| " + " | ".join(cells) + " |")
    rerun = []
    for n, e in zip(names, entries, strict=True):
        if e is None:
            continue
        cmds = [c for c in (_find_command(commands, k) for k in e.readme) if c]
        rerun.append(
            f"- **{n}:** "
            + (" and ".join(f"`{c}`" for c in cmds) if cmds else "see [README](README.md)")
        )
    notes_by_id = read_notes(readme.parent / "notes.md")
    means: list[str] = []
    for n, e in zip(names, entries, strict=True):
        note = notes_by_id.get(NOTE_IDS[n])
        if e is None or not note or not note["bullets"]:
            continue
        means += [f"### {n}", "", *(f"- {b}" for b in note["bullets"])]
        means += [f"- More: {note['more']}"] if note["more"] else []
        means.append("")
    if means:
        means = [
            "## What it means",
            "",
            "In plain words, from [`notes.md`](notes.md). A tie means too few runs to tell",
            "the arms apart, not proof that they are equal.",
            "",
            *means,
        ]
    intro = [
        f"Model spend in the log: {_money(total)} over {len(rows):,} lines.",
        f"Newest run {day}.",
        "Made by `cd backend && uv run python -m app.evals.overview`;",
        "only the What it means notes are typed by hand.",
    ]
    notes = [
        "Each row is the eval's latest run in [`results.jsonl`](results.jsonl)",
        "(newest date, then the later line).",
        "Spend adds up the eval's paid lines; a line an earlier run logged is not counted twice.",
        "The log is shown as it is: fixes made after a run (see [`changes.md`](changes.md))",
        "are not in its numbers.",
        "Fix agent: each model arm is judged on its own against both bars.",
        "Fix agent edge maps: a separate run of the ten edge maps, 3 runs each, kept out of the",
        "line above; the verdict is only that fair maps stay untouched. The goal-met counts are",
        "shown, not judged: 3 runs a map are too few to tell arms a run or two apart, so a tie is",
        "not proof they are equal.",
        "Fix memory: memory on against off in the newest set of runs, a comparison with no bar;",
        "a gap in requests or rounds is clear only if it is over twice its standard error.",
        "Total spend includes evals without a row (fix runs).",
    ]
    page = [
        "# Evals at a glance",
        "",
        f"**{headline}**",
        "",
        " ".join(intro),
        "",
        "![Fix agent: goal met and change cost per arm](overview-fix-agent.svg)",
        "",
        "![Sketch reading: wall and cover F1 per set](overview-sketch-reading.svg)",
        "",
        "## Scoreboard",
        "",
        *table,
        "",
        " ".join(notes),
        "",
        *means,
        "## Re-run",
        "",
        "From the repo root. More in [`README.md`](README.md).",
        "",
        *rerun,
        "",
    ]
    md = "\n".join(page)
    fix_svg = fix_agent_chart(fa) if fa.run else ""
    sketch_svg = sketch_chart(sets, sketch_f1_bar(by["sketch-reading"])) if sets else ""
    return md, fix_svg, sketch_svg


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--log", type=Path, default=RESULTS_PATH)
    p.add_argument("--out-dir", type=Path, default=EVALS_DIR)
    p.add_argument("--check", action="store_true", help="fail if the written files are out of date")
    a = p.parse_args(argv)
    built = dict(zip(OUT_FILES, build(a.log, a.out_dir / "README.md"), strict=True))
    if a.check:
        stale = [
            n
            for n, text in built.items()
            if not (a.out_dir / n).exists() or (a.out_dir / n).read_text(encoding="utf-8") != text
        ]
        for n in stale:
            print(f"out of date: {n}; run: cd backend && uv run python -m app.evals.overview")
        return 1 if stale else 0
    a.out_dir.mkdir(parents=True, exist_ok=True)
    for n, text in built.items():
        (a.out_dir / n).write_text(text, encoding="utf-8")
    print(f"wrote {a.out_dir / 'overview.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
