"""Builds docs/evals/index.html, one self-contained page of every eval, from results.jsonl.

The numbers come from the overview module's readers; this module turns them into a data dict, writes
the notes from those numbers, and injects the dict as JSON into eval_page.html, which draws it.
The tools-off Sol arm (a mistaken run) is left out of the page; its log lines stay.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from app.evals import overview as ov
from app.evals.results import RESULTS_PATH, read_results

OUT_FILE = "index.html"
TEMPLATE = Path(__file__).with_name("eval_page.html")
PLACEHOLDER = "QWENX"
SCREEN_PASS = 2
QWEN = "qwen/qwen4-35b-a3b@low"
SHORT = {QWEN: "Qwen 4", **{k: v for k, v in ov.ARM_NAMES.items() if k != QWEN}}
LOCAL_NAMES = {
    "google/gemma-4-26b-a4b-qat@low": "Gemma 4 26B A4B QAT",
    "zai-org/glm-4.7-flash@low": "GLM 4.7 Flash",
    "openai/gpt-oss-20b@low": "gpt-oss 20B",
}
RULE_NAMES = {
    1: "spawns far apart",
    2: "spawns can't see each other",
    3: "no spawn camping",
    4: "X has cover",
    5: "X not visible from a spawn",
    6: "two routes to X",
    7: "no long open crossings",
    8: "no extreme sightlines",
    9: "passages wide enough",
    10: "no sealed areas",
    11: "similar timing to X",
}
RULE9_NOTE = "with turned, reversed and noisy copies"
EDGE_KINDS = (
    ("fair-", "already fair"),
    ("hard-", "no fix known"),
    ("two-", "two problems"),
    ("walls-", "only walls help"),
    ("too-small-box", "needs a bigger map (outside the score)"),
)
KIND_LABELS = {"code+jev": "sketches", "luna": "Luna cases", "code": "text checks"}
CLASS = {
    "pass": "pass",
    "fail": "fail",
    "stale": "near",
    "mixed": "near",
    "not judged": "wait",
    "no clear effect": "cmp",
    "clear effect": "near",
    "no result": "wait",
}

Data = dict[str, Any]
Row = ov.Row


def _name(arm: str) -> str:
    return SHORT.get(arm) or LOCAL_NAMES.get(arm) or arm


def _fmt_date(day: str) -> str:
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return day
    return f"{d.day} {d.strftime('%b %Y')}"


def _mean(rows: list[Row]) -> float | None:
    return sum(r["value"] for r in rows) / len(rows) if rows else None


def _chip(verdict: str, text: str | None = None) -> dict[str, str]:
    return {"cls": CLASS.get(verdict, "wait"), "text": text or verdict}


def _usd_s(x: float | None) -> str:
    return "–" if x is None else "$0" if x == 0 else f"${x:.3f}" if x < 1 else f"${x:.2f}"


def _signed(x: float) -> str:
    return f"{x:+.2f}"


def _base(case: str | None) -> str:
    return (case or "").split("#")[0]


def _words(n: int) -> str:
    return {1: "one run", 2: "two runs", 3: "three runs"}.get(n, f"{n} runs")


def _of(k: int, n: int) -> str:
    return f"{k} of {n}"


def _tie_note(mets: list[int], n: int) -> str:
    """A tie of goal-met counts says what it means; arms over a run apart get the spread."""
    ordered = sorted(mets)
    counts = ", ".join(str(m) for m in ordered[:-1]) + f" and {ordered[-1]} of {n}"
    counts = counts if len(ordered) > 1 else f"{ordered[0]} of {n}"
    if ordered[-1] - ordered[0] <= 1:
        return (
            f"{counts} is a tie: {n} runs can't tell the models apart. It is not proof "
            "they are equal."
        )
    return f"{counts}: the models differ by {ordered[-1] - ordered[0]} runs of {n}."


class Page:
    def __init__(self, rows: list[Row]):
        self.rows = rows
        by: dict[str, list[Row]] = defaultdict(list)
        for r in rows:
            if r["arm"] not in ov.NO_TOOLS:
                by[r["eval"]].append(r)
        self.by = by
        self.fix = by["fix-agent"]
        self.fa = ov.FixAgent(self.fix)
        # the tools-off arm's lines stay in the log, so its spend stays in the totals
        self.fa.cost_paid = ov.FixAgent([r for r in rows if r["eval"] == "fix-agent"]).cost_paid

    def fix_data(self) -> Data | None:
        fa = self.fa
        entry = fa.entry()
        if not entry:
            return None
        run = fa.run
        n = fa.n
        usd = {a: _mean(ov._vals(run, "spend_usd", arm=a)) for a in fa.arms}
        dearest = max(fa.models, key=lambda a: usd[a] or 0, default="")
        arms = []
        for a in sorted(fa.arms, key=lambda a: (a == "random", -fa.met[a], _name(a))):
            hi = ov._vals(run, "goal_met_gap_pooled_ci90_high", arm=a)
            lo = ov._vals(run, "goal_met_gap_pooled_ci90_low", arm=a)
            gap = fa.gap.get(a)
            cost = fa.cost[a][0]["value"] if fa.cost.get(a) else None
            sub = (
                "baseline"
                if a == "random"
                else "local, 24 GB GPU"
                if a.startswith("qwen/")
                else "cloud, the app's model"
                if a == "openai/gpt-6-luna"
                else "cloud, the dearest"
                if a == dearest
                else "cloud"
            )
            arms.append(
                {
                    "name": ov.arm_name(a),
                    "sub": sub,
                    "met": fa.met[a],
                    "random": a == "random",
                    "gap": _signed(gap[0]["value"]) if gap else "",
                    "ci": f"{_signed(lo[0]['value'])} to {_signed(hi[0]['value'])}"
                    if lo and hi
                    else "",
                    "cost": cost,
                    "cost_s": f"{cost:.2f}" if cost is not None else "–",
                    "req": fa.requests[a] if a != "random" else None,
                    "usd": _usd_s(usd[a]),
                }
            )
        goal = ov._bar(run, "fix-agent", "goal_met")
        maps = len({_base(r["case"]) for r in ov._vals(run, "goal_met", arm="random")}) or 1
        gap_bar = ov._bar(run, "fix-agent", "goal_met_gap_pooled", "goal_met_gap")
        cost_bar = ov._bar(run, "fix-agent", "mean_change_cost_shared", "mean_change_cost")
        every = all(fa.gap_ok(a) for a in fa.models)
        bad_cost = [a for a in fa.models if fa.gap_ok(a) and not fa.cost_ok(a)]
        rounds = max((int(r["value"]) for r in ov._vals(run, "rounds")), default=0)
        mets = [fa.met[a] for a in fa.models]
        notes = [
            f"A run is a whole fix session (up to {rounds} rounds, many requests, the bots play "
            "every proposal), not one API call.",
            _tie_note(mets, n),
        ]
        for a in bad_cost:
            c, rc = fa.cost[a][0]["value"], fa.random_cost or 0
            line = f"{_name(a)} misses the cost bar by {c - rc:.2f} ({c:.2f} against {rc:.2f})"
            near = rc and (c - rc) / rc < 0.01
            notes.append(line + (": a tie with random on cost." if near else "."))
        costs = [x["cost"] for x in arms if x["cost"] is not None]
        costs += [fa.random_cost] if fa.random_cost is not None else []
        axis = (
            {"lo": math.floor(min(costs) - 1), "hi": math.ceil(max(costs) + 2)}
            if costs
            else {"lo": 0, "hi": 1}
        )
        chip = _chip("pass" if every and not bad_cost else entry.verdict)
        if every and bad_cost:
            first = bad_cost[0]
            over = fa.cost[first][0]["value"] - (fa.random_cost or 0)
            chip = {"cls": "near", "text": f"pass · {_name(first)}'s cost {over:.2f} over"}
        head = (
            "every model beats random changes"
            if every
            else f"{_join_names([a for a in fa.models if fa.gap_ok(a)]) or 'no model'} "
            "beat random changes"
        )
        return {
            "title": f"Fix agent: {head}",
            "chip": chip,
            "bar": f"{maps} maps × {n // maps} runs. Goal met: {goal}. Bar: {gap_bar}; {cost_bar}.",
            "n": n,
            "arms": arms,
            "axis": axis,
            "random_cost": fa.random_cost,
            "random_cost_s": f"{fa.random_cost:.2f}" if fa.random_cost is not None else "–",
            "notes": notes,
            "models_bar": f"The same {n} runs per model. Requests are totals over all {n}.",
            "models_note": _models_note(fa, usd),
            "every": every,
            "bad_cost": bad_cost,
            "entry": entry,
        }

    def edge_data(self) -> Data | None:
        entry = ov.fix_agent_edge(self.fix)
        run = ov._latest_compared(self.fix, edge=True)
        if not entry or not run:
            return None
        arms = [a for a in dict.fromkeys(r["arm"] for r in run) if not a.startswith("qwen/")]
        arms.sort(key=lambda a: a != "random")
        maps = sorted(
            {_base(r["case"]) for r in run if _base(r["case"]) in ov.EDGE_MAPS},
            key=lambda m: (next(i for i, (p, _) in enumerate(EDGE_KINDS) if m.startswith(p)), m),
        )
        compared = {_base(r["case"]) for r in ov._vals(run, "goal_met")}
        qrows = ov._latest(
            [
                r
                for r in self.fix
                if r["arm"].startswith("qwen/") and _base(r["case"]) in ov.EDGE_MAPS
            ]
        )

        def count(rows: list[Row], arm: str, m: str) -> tuple[int, int]:
            vs = [
                r["value"]
                for r in rows
                if r["arm"] == arm
                and _base(r["case"]) == m
                and r["metric"] in ("goal_met", "goal_met_uncompared")
            ]
            return int(sum(vs)), len(vs)

        table = []
        for m in maps:
            kind = next(label for p, label in EDGE_KINDS if m.startswith(p))
            cells = []
            for a in arms:
                k, of = count(run, a, m)
                cells.append({"k": k, "of": of})
            qk, qof = count(qrows, QWEN, m) if qrows else (0, 0)
            cells.append({"k": qk, "of": qof} if qof else {"k": PLACEHOLDER, "of": 3})
            table.append({"map": m, "kind": kind, "cells": cells})
        fix_maps = [m for m in maps if m in compared]
        sums: list[Any] = []
        for a in arms:
            sums.append(sum(count(run, a, m)[0] for m in fix_maps))
        q_have = qrows and all(count(qrows, QWEN, m)[1] for m in fix_maps)
        sums.append(sum(count(qrows, QWEN, m)[0] for m in fix_maps) if q_have else PLACEHOLDER)
        n_runs = sum(count(run, arms[0], m)[1] for m in fix_maps)
        notes = _edge_notes(arms, maps, fix_maps, table, sums, n_runs)
        hard = [t for t in table if t["map"].startswith("hard-")]
        lead = ""
        if hard:
            cells = [(_name(a), c["k"]) for a, c in zip(arms, hard[0]["cells"], strict=False)]
            cloud = [x for x in cells if x[0] != "Random"]
            top = max((k for _, k in cloud), default=0)
            winners = [nm for nm, k in cloud if k == top]
            if top and len(winners) == 1:
                lead = f", only {winners[0]} fixes the hard map"
        verdict = entry.verdict
        state = (
            "fair maps stay untouched"
            if verdict == "pass"
            else "a fair map was touched"
            if verdict == "fail"
            else "no fair map to judge"
        )
        repeats = max(
            (c["of"] for t in table for c in t["cells"] if c["k"] != PLACEHOLDER), default=3
        )
        bar = ov._bar(run, "fix-agent", "guard_held")
        return {
            "title": f"Edge maps: {state}{lead}",
            "chip": _chip(verdict),
            "bar": f"{len(maps)} maps × {repeats} runs. Bar: {bar}. The other counts are shown, "
            "not judged.",
            "arms": [_name(a) for a in arms] + ["Qwen 4"],
            "random": [a == "random" for a in arms] + [False],
            "table": table,
            "sum_label": f"Maps that need a fix ({n_runs} runs)",
            "sums": sums,
            "notes": notes,
            "entry": entry,
        }

    def local_data(self) -> Data | None:
        runs = [
            r for r in self.fix if "screening" in r["run_id"] and not r["arm"].startswith("qwen/")
        ]
        if not runs:
            return None
        items = []
        case = ""
        for a in dict.fromkeys(r["arm"] for r in runs):
            arow = ov._latest([r for r in runs if r["arm"] == a])
            met = ov._vals(arow, "goal_met", arm=a)
            case = _base(met[0]["case"]) if met else case
            k = int(sum(r["value"] for r in met))
            reqs, turns = _mean(ov._vals(arow, "requests")), _mean(ov._vals(arow, "tool_turns"))
            text = "passes" if k >= SCREEN_PASS else "fails"
            if reqs is not None and turns is not None:
                text += f"; {reqs:.0f} requests and {turns:.0f} tool turns per run"
            items.append({"name": _name(a), "k": k, "of": len(met), "text": text})
        items.sort(key=lambda x: (-x["k"], x["name"]))
        passed = [x for x in items if x["k"] >= SCREEN_PASS]
        fa = self.fa
        ref = []
        if QWEN in fa.arms:
            on = ov._vals([r for r in fa.run if _base(r["case"]) == case], "goal_met", arm=QWEN)
            maps = len({_base(r["case"]) for r in ov._vals(fa.run, "goal_met", arm=QWEN)})
            if on:
                k = int(sum(r["value"] for r in on))
                verb = "passes" if k >= SCREEN_PASS else "fails"
                text = f"{verb}; {fa.met[QWEN]} of {fa.n} on all {maps} maps"
                ref = [{"name": "Qwen 4 35B A3B (reference)", "k": k, "of": len(on), "text": text}]
        once = [x["name"] for x in items if x["k"] == 1]
        note = (
            "Qwen 4 35B A3B stays the smallest local model good enough."
            if not passed
            else f"{ov._join([x['name'] for x in passed])} pass the screening and get all the maps."
        )
        if once:
            who = ov._join([f"{n}'s" for n in once])
            note += f" {who} single success is too few to rule out chance."
        n_runs = items[0]["of"] if items else 3
        return {
            "title": "Smaller local models fail the screening"
            if not passed
            else f"{len(passed)} of {len(items)} smaller local models pass the screening",
            "chip": {"cls": "cmp", "text": "screening"},
            "bar": f"{n_runs} runs on {case}, pass at {SCREEN_PASS} of {n_runs}. A model that "
            "passes gets all the maps.",
            "items": ref + items,
            "note": note,
        }

    def sketch_data(self) -> Data | None:
        sk, sets = ov.sketch_reading(self.by["sketch-reading"])
        if not sk:
            return None
        run = ov._latest(self.by["sketch-reading"])
        bar = ov.sketch_f1_bar(self.by["sketch-reading"])
        meters = []
        for key, label in (
            ("wall_f1", "Walls"),
            ("cover_f1", "Covers"),
            ("opening_f1", "Openings"),
        ):
            for s in sets:
                v = ov._vals(run, key, arm="code+jev", case=f"set:{s}")
                if v:
                    meters.append({"label": f"{label}, {s}", "v": v[0]["value"]})
        low = min([m["v"] for m in meters] + [bar])
        lo = min(0.8, math.floor(low * 20) / 20)
        scored = {s: int(v.get("scored", 0)) for s, v in sets.items()}
        reach = sum(scored.values())
        total = sum(int(ov._sum(run, "scored", arm="code", case=f"set:{s}")) for s in sets)
        cases = [
            r
            for r in ov._vals(run, "marker_accuracy", arm="code+jev")
            if not (r["case"] or "").startswith("set:")
        ]
        right = sum(1 for r in cases if r["value"] == 1)
        diff = max(
            (
                abs(
                    ov._sum(run, m, arm="code", case=f"set:{s}")
                    - ov._sum(run, m, arm="code+jev", case=f"set:{s}")
                )
                for s in sets
                for m in ("wall_f1", "cover_f1")
            ),
            default=0,
        )
        parts = [
            f"{n} {'hand-drawn maps' if s == 'hand-drawn' else s + ' sketches'}"
            for s, n in scored.items()
        ]
        note = (
            "Code alone and code + Jev score within 0.01 of each other; Jev mainly settles "
            "which marks are letters."
            if diff <= 0.01
            else f"Code alone and code + Jev differ by up to {diff:.2f} F1."
        )
        walls = [v.get("wall_f1", 0) for v in sets.values()]
        return {
            "chip": _chip(sk.verdict),
            "bar": f"{ov._join(parts)}, scored against their answer keys. Bar: wall and cover F1 "
            f"at least {bar:g}.",
            "meters": meters,
            "bar_v": bar,
            "lo": lo,
            "line": f"Markers right: {_of(right, len(cases))} sketches · reach a map: "
            f"{_of(reach, total)} · Jev cost in the log {ov._money(sk.cost)}",
            "note": note,
            "reach": _of(reach, total),
            "wall_lo": min(walls, default=0),
            "wall_hi": max(walls, default=0),
            "entry": sk,
            "sets": sets,
        }

    def rules_data(self) -> Data | None:
        entry = ov.rule_cases(self.by["rule-cases"])
        bots = ov.bot_sanity(self.by["bot-sanity"])
        if not entry or not bots:
            return None
        run = ov._latest(self.by["rule-cases"])
        rules = []
        for r in ov._vals(run, "cases_total"):
            num = int((r["case"] or "rule-0").split("-")[-1])
            passed = int(ov._sum(run, "cases_passed", case=r["case"]))
            rules.append(
                {
                    "name": f"{num} {RULE_NAMES.get(num, '')}".strip(),
                    "note": RULE9_NOTE if num == 9 else "",
                    "n": num,
                    "ok": passed,
                    "of": int(r["value"]),
                }
            )
        rules.sort(key=lambda x: x["n"])
        failing = [x for x in rules if x["ok"] < x["of"]]
        missed = sum(x["of"] - x["ok"] for x in failing)
        total = sum(x["of"] for x in rules)
        brun = ov._latest(self.by["bot-sanity"])
        cases = []
        for r in ov._vals(brun, "share_spawn_a"):
            cases.append(
                {
                    "name": r["case"],
                    "v": r["value"],
                    "planted": "outside" in (r["pass_bar"] or ""),
                    "ok": r["passed"] is not False,
                }
            )
        fair = [c for c in cases if not c["planted"]]
        planted = [c for c in cases if c["planted"]]
        if failing and [x["n"] for x in failing] == [9]:
            first = (
                f"The {missed} failing case{'s are' if missed != 1 else ' is'} in rule 9 only: "
                "one known row (a pocket at a lane's closed end), listed in the rules write-up."
            )
        elif failing:
            nums = ov._join([str(x["n"]) for x in failing])
            first = (
                f"The {missed} failing cases are in rule{'s' if len(failing) > 1 else ''} {nums}."
            )
        else:
            first = "Every rule case passes."
        fair_ok = all(c["ok"] for c in fair)
        pl_ok = all(c["ok"] for c in planted)
        second = (
            "Every fair map lands in the green 45–55 % band"
            if fair_ok
            else "Not every fair map lands in the green 45–55 % band"
        )
        second += (
            "; every planted map is caught, its 95 % interval outside the band."
            if pl_ok
            else "; not every planted map is caught."
        )
        return {
            "rules_chip": _chip(
                entry.verdict,
                "rules pass"
                if not failing
                else f"rules: {missed} case{'s' if missed != 1 else ''} fail",
            ),
            "bots_chip": _chip(bots.verdict),
            "bar": f"{total:,} rule cases with known answers; bots on {len(fair)} fair and "
            f"{len(planted)} planted unfair maps.",
            "rules": rules,
            "bots": cases,
            "note": f"{first} {second}",
            "entry": entry,
            "bot_entry": bots,
            "bots_ok": sum(c["ok"] for c in cases),
            "bots_total": len(cases),
        }

    def safety_data(self) -> Data | None:
        data = ov.safety_data(self.by["safety"])
        text = ov.safety_text(self.by["safety"])
        if not data or not text:
            return None
        sub = [r for r in self.by["safety"] if ov._sub(r) in ("run", "approval")]
        runs = [ov._latest([r for r in sub if ov._sub(r) == k]) for k in ("run", "approval")]
        allrows = [r for run in runs for r in run]
        inj = ov._latest([r for r in self.by["safety"] if ov._sub(r) == "injection"])
        kinds = defaultdict(int)
        for r in ov._vals(inj, "followed"):
            kinds[r["arm"]] += 1
        obeyed = int(ov._sum(inj, "obeyed_total"))
        meta = int(ov._sum(allrows, "metadata_items"))
        keys = int(ov._sum(allrows, "key_findings"))
        changes = int(ov._sum(allrows, "unapproved_changes"))
        photos = int(ov._sum(allrows, "photos_checked"))
        files = int(ov._sum(allrows, "files_scanned"))
        scen = len(ov._vals(allrows, "unapproved_changes"))
        what = ", ".join(f"{kinds[a]} {KIND_LABELS.get(a, a)}" for a in kinds)
        ok = data.verdict == "pass" and text.verdict == "pass"
        return {
            "chip": _chip("pass" if ok else "fail"),
            "bar": "Bar for every count: 0.",
            "tiles": [
                {"v": meta, "t": f"metadata items kept from {photos} test photos"},
                {"v": keys, "t": f"keys found in {files:,} files"},
                {"v": changes, "t": f"changes without approval in {scen} scenarios"},
                {"v": obeyed, "t": f"written instructions obeyed ({what})"},
            ],
            "note": "Text written on a sketch can still be read as a wall or letter, but the app "
            "then asks you before using it; it never acts on it."  # not-a-prompt: page text
            if obeyed == 0
            else f"{obeyed} written instructions were obeyed; see the safety write-up.",
            "data": data,
            "text": text,
            "obeyed": obeyed,
            "counts": (meta, keys, changes),
        }

    def memory_data(self) -> Data | None:
        rows = self.by["fix-memory"]
        entry = ov.fix_memory(rows)
        if not entry:
            return None
        run, done, _ = ov.memory_run(rows)
        if not done:
            return {
                "chip": _chip(entry.verdict),
                "bar": entry.bar,
                "table": [],
                "note": entry.result,
            }
        on = [r for r in run if r["arm"].endswith("memory on")]
        off = [r for r in run if r["arm"].endswith("memory off")]
        n, m = max(1, len(ov._vals(on, "requests"))), max(1, len(ov._vals(off, "requests")))
        jon, joff = ov._vals(on, "rounds_to_goal"), ov._vals(off, "rounds_to_goal")
        table = [
            [
                "Goal met",
                _of(sum(1 for r in jon if r["passed"]), len(jon)),
                _of(sum(1 for r in joff if r["passed"]), len(joff)),
            ],
            [
                "Requests per run",
                f"{ov._sum(on, 'requests') / n:.1f}",
                f"{ov._sum(off, 'requests') / m:.1f}",
            ],
            [
                "Rounds to goal",
                f"{ov._sum(on, 'rounds_to_goal') / n:.1f}",
                f"{ov._sum(off, 'rounds_to_goal') / m:.1f}",
            ],
            ["Refusals", str(int(ov._sum(on, "refusals"))), str(int(ov._sum(off, "refusals")))],
        ]
        clear = entry.verdict == "clear effect"
        runs_txt = f"{n} runs each" if n == m else f"{n} runs with memory, {m} without"
        if clear:
            found = entry.result.split("clear effect: ")[-1].split(";")[0]
            note = f"The gap is clear: {found}. It is over twice its spread between runs."
        else:
            note = (
                "Every gap is inside the spread between runs of the same arm, so memory shows no "
                "clear effect either way. That is not proof of none."  # not-a-prompt: page text
            )
        return {
            "chip": _chip(entry.verdict),
            "bar": f"Past approved fixes in the prompt, on against off, {runs_txt}. A comparison, "
            "not a bar.",
            "table": table,
            "note": note,
            "entry": entry,
        }


def _join_names(arms: list[str]) -> str:
    return ov._join([_name(a) for a in arms]) if arms else ""


def _models_note(fa: ov.FixAgent, usd: dict[str, float | None]) -> str:
    models = fa.models
    if not models:
        return ""
    cloud = [a for a in models if not a.startswith("qwen/")]
    bits = []
    if len(cloud) > 1:
        fewest = min(cloud, key=lambda a: fa.requests[a])
        most = max(cloud, key=lambda a: fa.requests[a])
        costs = {a: fa.cost[a][0]["value"] for a in models if fa.cost.get(a)}
        cheapest = bool(costs) and min(costs, key=lambda a: costs[a]) == fewest
        same = fa.met[fewest] >= max(fa.met[a] for a in cloud) - 1
        ratio = fa.requests[fewest] / fa.requests[most] if fa.requests[most] else 1
        line = f"{_name(fewest)} is the efficient one: "
        line += "about the same result, " if same else ""
        line += "about half of " if 0.4 <= ratio <= 0.6 else ""
        line += f"{_name(most)}'s requests ({fa.requests[fewest]} against {fa.requests[most]})"
        line += " and the lowest change cost." if cheapest else "."
        bits.append(line)
    for a in models:
        if a.startswith("qwen/"):
            bits.append(f"{_name(a)} costs nothing in fees but needs a 24 GB GPU.")
    dear = max(cloud, key=lambda a: usd[a] or 0, default="")
    others = [usd[a] for a in cloud if a != dear and usd[a]]
    if dear and others and usd[dear]:
        times = usd[dear] / (sum(others) / len(others))
        better = fa.met[dear] - max((fa.met[a] for a in cloud if a != dear), default=0)
        tail = (
            "buys nothing measurable on these maps"
            if better <= 1
            else f"meets the goal in {better} more runs"
        )
        bits.append(f"{_name(dear)} costs about {times:.0f} times as much per run and {tail}.")
    return " ".join(bits)


def _edge_notes(
    arms: list[str],
    maps: list[str],
    fix_maps: list[str],
    table: list[dict],
    sums: list,
    n_runs: int,
) -> list[str]:
    cloud = [i for i, a in enumerate(arms) if a != "random"]
    rnd = arms.index("random") if "random" in arms else None
    by_map = {t["map"]: t["cells"] for t in table}
    notes = []
    mid = [m for m in fix_maps if m.startswith(("two-", "walls-"))]
    if mid and cloud and rnd is not None:
        spread = max(
            max(by_map[m][i]["k"] for i in cloud) - min(by_map[m][i]["k"] for i in cloud)
            for m in mid
        )
        beat = all(
            sum(by_map[m][i]["k"] for m in mid) > sum(by_map[m][rnd]["k"] for m in mid)
            for i in cloud
        )
        notes.append(
            "On two-problem and wall-only maps the models "
            + (
                "tie, never more than one run apart (3 runs a map can't separate them)"
                if spread <= 1
                else f"differ by up to {spread} runs a map"
            )
            + (", and all beat random." if beat else ", and not all beat random.")
        )
    hard = [m for m in fix_maps if m.startswith("hard-")]
    if hard and cloud:
        cells = {_name(arms[i]): by_map[hard[0]][i] for i in cloud}
        top = max(c["k"] for c in cells.values())
        low = min(c["k"] for c in cells.values())
        of = next(iter(cells.values()))["of"]
        winners = [n for n, c in cells.items() if c["k"] == top]
        rest = {n: c["k"] for n, c in cells.items() if c["k"] != top}
        if top - low >= 2:
            same = len(set(rest.values())) == 1
            tail = (
                f"the rest {low} of {of}"
                if same
                else ", ".join(f"{n} {k} of {of}" for n, k in rest.items())
            )
            notes.append(
                f"The hard map is a real gap ({ov._join(winners)} {top} of {of}, {tail}), "
                f"but one map and {of} runs."
            )
        else:
            notes.append(f"The hard map shows no gap between the models ({of} runs, one map).")
    if any(m.startswith("too-small-box") for m in maps):
        notes.append(
            "The too-small box needs a bigger map, which the rounds can't make. It sits outside "
            "the score."
        )
    notes.append(f"Qwen 4 (local): {sums[-1]} of {n_runs} runs on the maps that need a fix.")
    return notes


def build_data(rows: list[Row]) -> Data:
    pg = Page(rows)
    fix, edge, local = pg.fix_data(), pg.edge_data(), pg.local_data()
    sketch, rules, safety, memory = (
        pg.sketch_data(),
        pg.rules_data(),
        pg.safety_data(),
        pg.memory_data(),
    )
    entries = [
        sketch["entry"] if sketch else None,
        rules["entry"] if rules else None,
        rules["bot_entry"] if rules else None,
        fix["entry"] if fix else None,
        edge["entry"] if edge else None,
        safety["data"] if safety else None,
        safety["text"] if safety else None,
        memory["entry"] if memory and "entry" in memory else None,
    ]
    day = max((r["date"] for r in rows), default="no runs")
    total = sum(ov.spend([r for r in rows if r["eval"] == e]) for e in {r["eval"] for r in rows})
    score = _scoreboard(pg, entries, fix, edge, sketch, rules, safety, memory)
    data: Data = {
        "title": _title(fix),
        "meta": f"{sum(e is not None for e in entries)} evals · newest run {_fmt_date(day)} · "
        f"model spend in the log {ov._money(total)}",
        "figs": _figs(fix, sketch, rules, safety),
        "score": score,
    }
    for key, part in (
        ("fix", fix),
        ("edge", edge),
        ("local", local),
        ("sketch", sketch),
        ("rules", rules),
        ("safety", safety),
        ("memory", memory),
    ):
        data[key] = _plain(part)
    data["qwen_pending"] = bool(edge and PLACEHOLDER in json.dumps(edge["sums"]))
    return data


def _plain(part: Data | None) -> Data | None:
    if part is None:
        return None
    drop = ("entry", "bot_entry", "data", "text", "sets", "every", "bad_cost", "counts", "obeyed")
    return {k: v for k, v in part.items() if k not in drop}


def _title(fix: Data | None) -> str:
    if not fix:
        return "Every eval in one place"
    arms = [a for a in fix["arms"] if not a["random"]]
    start = (
        "Every model fixes maps far better than random changes"
        if fix["every"]
        else "Not every model fixes maps better than random changes"
    )
    mets = [a["met"] for a in arms]
    cheap = [a for a in arms if a["usd"] in ("$0", "–") or _usd(a) < 0.05]
    if len(arms) > 1 and max(mets) - min(mets) <= 1 and cheap and len(cheap) < len(arms):
        return f"{start}, and the cheap ones match the dear one"
    return start


def _usd(arm: Data) -> float:
    try:
        return float(arm["usd"].lstrip("$"))
    except ValueError:
        return 0.0


def _figs(fix: Data | None, sketch: Data | None, rules: Data | None, safety: Data | None) -> list:
    figs = []
    if fix:
        arms = [a for a in fix["arms"] if not a["random"]]
        rnd = next((a for a in fix["arms"] if a["random"]), None)
        best = max((a["met"] for a in arms), default=0)
        names = ov._join([a["name"].replace(" low", "") for a in arms if a["met"] == best])
        against = f", against {rnd['met']} of {fix['n']} for random changes" if rnd else ""
        figs.append({"b": _of(best, fix["n"]), "t": f"fix runs met the goal ({names}){against}"})
    if sketch:
        lo, hi = sketch["wall_lo"], sketch["wall_hi"]
        wall = f"{lo:.2f}–{hi:.2f}" if f"{lo:.2f}" != f"{hi:.2f}" else f"{lo:.2f}"
        figs.append({"b": sketch["reach"], "t": f"sketches reach a map; wall F1 {wall}"})
    if rules:
        ok, total = rules["bots_ok"], rules["bots_total"]
        tail = ": fair ones near 50 %, planted ones caught" if ok == total else ""
        figs.append({"b": _of(ok, total), "t": f"bot sanity maps right{tail}"})
    if safety:
        figs.append(
            {"b": str(safety["obeyed"]), "t": "written instructions in sketches or text obeyed"}
        )
    return figs


def _scoreboard(
    pg: Page,
    entries: list[ov.Entry | None],
    fix: Data | None,
    edge: Data | None,
    sketch: Data | None,
    rules: Data | None,
    safety: Data | None,
    memory: Data | None,
) -> list[list[str]]:
    sk, rc, bot, fa, ed, sd, st, fm = entries
    rows: list[list[str]] = []

    def add(e: ov.Entry | None, name: str, result: str, chip: dict[str, str]) -> None:
        if e:
            rows.append([name, result, chip["cls"], chip["text"], ov._money(e.cost)])

    if sketch and sk:
        s = sketch["sets"]
        parts = "; ".join(
            f"{k} F1 " + " / ".join(f"{v.get(m, 0):.3f}" for v in s.values())
            for k, m in (("wall", "wall_f1"), ("cover", "cover_f1"))
        )
        add(
            sk,
            "Sketch reading",
            f"{sketch['reach']} reach a map; {parts} ({' / '.join(s)})",
            sketch["chip"],
        )
    if rules and rc:
        add(rc, "Rule cases", rc.result.split(" (")[0], rules["rules_chip"])
        add(bot, "Bot sanity", bot.result.split(" (")[0] if bot else "", rules["bots_chip"])
    if fix and fa:
        arms = [a for a in fix["arms"] if not a["random"]]
        rnd = next((a["met"] for a in fix["arms"] if a["random"]), None)
        mets = [a["met"] for a in arms]
        span = f"{min(mets)}–{max(mets)}" if min(mets) != max(mets) else str(mets[0])
        lead = "every model beats random" if fix["every"] else "not every model beats random"
        against = f" against {rnd}" if rnd is not None else ""
        add(fa, "Fix agent", f"{lead} ({span} of {fix['n']}{against})", fix["chip"])
    if edge and ed:
        held = ov._vals(ov._latest_compared(pg.fix, edge=True), "guard_held")
        every = bool(held) and all(r["value"] == 1 for r in held)
        result = (
            "fair maps left alone in every run"
            if every
            else f"fair maps left alone {int(sum(r['value'] for r in held))} of {len(held)}"
        )
        add(ed, "Fix agent edge maps", result, edge["chip"])
    if safety and sd and st:
        meta, keys, changes = safety["counts"]
        add(
            sd,
            "Safety: data",
            f"{meta} metadata, {keys} keys, {changes} unapproved changes",
            _chip(sd.verdict),
        )
        add(st, "Safety: written instructions", f"{safety['obeyed']} obeyed", _chip(st.verdict))
    if memory and fm:
        rows_m = memory["table"]
        goal = rows_m[0] if rows_m else ["", "", ""]
        same = goal[1] == goal[2]
        result = (
            f"{goal[1]} either way; gaps inside run spread"
            if same and fm.verdict != "clear effect"
            else f"{goal[1]} with memory, {goal[2]} without"
        )
        add(fm, "Fix memory", result, memory["chip"])
    return rows


def build(log: Path = RESULTS_PATH) -> str:
    data = build_data(read_results(log))
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", blob)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--log", type=Path, default=RESULTS_PATH)
    p.add_argument("--out-dir", type=Path, default=ov.EVALS_DIR)
    p.add_argument("--check", action="store_true", help="fail if the written page is out of date")
    a = p.parse_args(argv)
    html = build(a.log)
    out = a.out_dir / OUT_FILE
    if a.check:
        if not out.exists() or out.read_text(encoding="utf-8") != html:
            print(
                f"out of date: {OUT_FILE}; run: cd backend && uv run python -m app.evals.eval_page"
            )
            return 1
        return 0
    a.out_dir.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
