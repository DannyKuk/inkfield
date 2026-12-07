"""The sketch-reading eval: reads every eval sketch, scores it against its key, logs the results.

Run from backend/: `uv run python -m app.evals.sketch_eval [--live] [--only NAME] [--no-log]`.
Replay is the default; --live records the Jev answers that have no recording yet.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from app.evals.results import RESULTS_PATH, append_result, default_run_id
from app.evals.sketch_fit import Fit, fit_key, place
from app.evals.sketch_match import (
    Counts,
    Plan,
    Score,
    all_missed,
    letter_truth,
    marker_hits,
    score,
)
from app.layout import Layout
from app.llm.cost import CallStore, RunLedger
from app.llm.decision import DecisionClient
from app.llm.recording import ReplayMiss
from app.prompts import load_prompt
from app.reader import Reading, load_image, read_sketch
from app.reader.markers import Letter, MarkerQuestion, ask_letters, check_markers
from app.settings import Settings

EVAL = "sketch-reading"
REPO = Path(__file__).resolve().parents[3]
TESTS = REPO / "backend" / "tests" / "fixtures"
GENERATED = TESTS / "eval_sketches"
MAPS = TESTS / "eval_maps"
PHOTOS = REPO / "docs" / "evals" / "photos"  # <map>-<medium>.png, top level only
MEDIA = ("paper", "whiteboard", "tablet")
CODE, JEV = "code", "code+jev"
KINDS = ("generated", "hand-drawn")
BAR_F1, BAR_MARKERS = 0.9, 1.0
CASE_BUDGET_USD = 0.02  # per sketch; a Jev request costs about $0.0004
JEV_REQUEST_USD = 0.0004
FIT_CHECK_M = 0.1  # a key fitted onto its own plain warp must land this close, or the fit is broken
BAR_TEXT = {
    "wall_f1": "wall F1 at least 0.9",
    "cover_f1": "cover F1 at least 0.9",
    "marker_accuracy": "all markers right after the count check",
}


@dataclass(frozen=True)
class Case:
    id: str
    kind: str  # "generated" or "hand-drawn"
    key: Plan  # generated: in the reading's frame; hand-drawn: the layout, fitted to the photo
    image: Path | None  # None: a hand-drawn map without a photo yet
    unwarped: Plan | None = None  # generated without perspective: the key before its warp


@dataclass
class ArmResult:
    arm: str
    score: Score | None = None  # None: not scored
    markers: dict[str, bool] | None = None
    skipped: str = ""  # why nothing was scored: "not recorded" or "count check failed"
    count_failure: bool = False
    letter_mistake: bool | None = None  # None: no letters asked
    caught: bool | None = None  # a letter mistake the count check stopped
    requests: int = 0
    cost_usd: float = 0.0


@dataclass
class CaseResult:
    case: Case
    seconds: float = 0.0
    fit: Fit | None = None
    fit_check: float | None = None  # metres the fit lands from a generated sketch's known warp
    skipped: str = ""
    arms: list[ArmResult] = field(default_factory=list)


class ScorerBug(RuntimeError):
    """The fit missed a known warp: the scorer itself is wrong, so the run stops."""


def generated_cases(folder: Path = GENERATED) -> list[Case]:
    out = []
    for truth in sorted(folder.glob("*.truth.json")):
        data = json.loads(truth.read_text())
        key = Plan.from_layout(Layout.model_validate(data["truth_image"]))
        flat = list(data["transform"]["map_to_image_px"][2]) == [0, 0, 1]
        unwarped = Plan.from_layout(Layout.model_validate(data["truth_map"])) if flat else None
        out.append(Case(data["id"], "generated", key, folder / data["image"], unwarped))
    return out


def hand_cases(maps: Path = MAPS, photos: Path = PHOTOS) -> list[Case]:
    """One case per photo (`<map>-<medium>.png`); a map with none is one skipped case."""
    out = []
    for path in sorted(maps.glob("*.layout.json")):
        name = path.name.removesuffix(".layout.json")
        key = Plan.from_layout(Layout.model_validate_json(path.read_text()))
        found = [(m, photos / f"{name}-{m}.png") for m in MEDIA]
        found = [(m, p) for m, p in found if p.is_file()]
        out += [Case(f"{name}-{m}", "hand-drawn", key, p) for m, p in found]
        if not found:
            out.append(Case(name, "hand-drawn", key, None))
    return out


def drawn(reading: Reading) -> Plan:
    return Plan(
        tuple((tuple(w.a), tuple(w.b)) for w in reading.walls),
        tuple((tuple(map(tuple, c.points)), c.height) for c in reading.covers),
    )


# ------------------------------------------------------------------------------------ run ----
class Jev:
    """Asks Jev for the letters: from the recordings, and with `live` from the model if missing."""

    def __init__(self, live: bool, run_id: str) -> None:
        self.live = live
        self.replay = DecisionClient(Settings(_env_file=None, model_mode="replay"), ledger=None)
        self.store = CallStore(Path(tempfile.mkdtemp()) / "calls.sqlite") if live else None
        self.run_id = run_id

    def letters(self, reading: Reading, case_id: str) -> tuple[list[Letter] | None, int, float]:
        """The letters, the live requests made and what they cost; None when not recorded."""
        try:
            return ask_letters(reading, self.replay), 0, 0.0
        except ReplayMiss:
            if not self.live:
                return None, 0, 0.0
        assert self.store is not None
        ledger = RunLedger(self.store, f"{self.run_id}:{case_id}", CASE_BUDGET_USD)
        client = DecisionClient(Settings(model_mode="record"), ledger=ledger)
        letters = ask_letters(reading, client)
        calls = self.store.calls(f"{self.run_id}:{case_id}")
        return letters, len(calls), self.store.total(f"{self.run_id}:{case_id}")


def fit_check(unwarped: Plan, warped: Plan) -> float:
    """How far the fit of `unwarped` onto `warped` lands from it, at the farthest point."""
    found = fit_key(unwarped, warped)
    if not found.ok:
        return float("inf")

    def points(plan: Plan) -> np.ndarray:
        return np.array([p for w in plan.walls for p in w] + [p for c, _ in plan.covers for p in c])

    return float(np.hypot(*(found.map(points(unwarped)) - points(warped)).T).max())


def run_case(case: Case, jev: Jev) -> CaseResult:
    result = CaseResult(case)
    if case.image is None:
        result.skipped = "no photo yet"
        return result
    if case.unwarped is not None:
        result.fit_check = fit_check(case.unwarped, case.key)
        if not result.fit_check < FIT_CHECK_M:
            raise ScorerBug(
                f"{case.id}: the fit lands {result.fit_check:.3f} m from the known warp "
                f"(limit {FIT_CHECK_M} m)"
            )
    reading = read_sketch(load_image(case.image))
    result.seconds = reading.pixels.seconds
    key = case.key
    if case.kind == "hand-drawn":
        result.fit = fit_key(case.key, drawn(reading))
        if result.fit.ok:
            key = place(case.key, result.fit.map)
        else:
            result.arms = [failed_fit(arm, case.key) for arm in (CODE, JEV)]
            return result
    result.arms = [code_arm(key, reading), jev_arm(key, reading, case.id, jev)]
    return result


def failed_fit(arm: str, key: Plan) -> ArmResult:
    """Every key item a miss, and no marker found."""
    return ArmResult(arm, all_missed(key), {label: False for label, _ in key.markers})


def code_arm(key: Plan, reading: Reading) -> ArmResult:
    blobs = [("", (c.position[0], c.position[1])) for c in reading.cutouts]
    return ArmResult(CODE, score(key, drawn(reading)), marker_hits(key, blobs, labelled=False))


def jev_arm(key: Plan, reading: Reading, case_id: str, jev: Jev) -> ArmResult:
    letters, requests, cost = jev.letters(reading, case_id)
    out = ArmResult(JEV, requests=requests, cost_usd=cost)
    if letters is None:
        out.skipped = "not recorded"
        return out
    wrong = [
        x
        for x in letters
        if x.label != letter_truth(key, (reading.cutouts[x.index].position[:2]))  # type: ignore[arg-type]
    ]
    checked = check_markers(reading, letters)
    out.letter_mistake = bool(wrong)
    if isinstance(checked, MarkerQuestion):
        out.count_failure = True
        out.skipped = "count check failed"
        out.caught = True if wrong else None
        return out
    out.caught = False if wrong else None
    m = checked.markers
    found = [("A", tuple(m.spawn_a)), ("B", tuple(m.spawn_b)), ("X", tuple(m.objective))]
    placed = Plan(
        tuple((tuple(w.a), tuple(w.b)) for w in checked.walls),
        tuple((tuple(map(tuple, c.points)), c.height) for c in checked.covers),
    )
    out.score = score(key, placed)
    out.markers = marker_hits(key, found, labelled=True)
    return out


# ---------------------------------------------------------------------------------- totals ----
@dataclass
class SetTotals:
    walls: Counts = field(default_factory=Counts)
    covers: Counts = field(default_factory=Counts)
    openings: Counts = field(default_factory=Counts)
    marker_hits: int = 0
    marker_total: int = 0
    scored: int = 0
    count_failures: int = 0
    mistakes: int = 0
    caught: int = 0


def totals(results: Sequence[CaseResult], kind: str, arm: str) -> SetTotals:
    out = SetTotals()
    for r in results:
        if r.case.kind != kind:
            continue
        for a in r.arms:
            if a.arm != arm:
                continue
            out.count_failures += a.count_failure
            out.mistakes += bool(a.letter_mistake)
            out.caught += bool(a.caught)
            if a.score is None:
                continue
            out.scored += 1
            out.walls.add(a.score.walls)
            out.covers.add(a.score.covers)
            out.openings.add(a.score.openings)
            if a.markers is not None:
                out.marker_hits += sum(a.markers.values())
                out.marker_total += len(a.markers)
    return out


# ------------------------------------------------------------------------------------- log ----
def commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip() or "unknown"
    except OSError, subprocess.CalledProcessError:
        return "unknown"


class Logger:
    def __init__(self, run_id: str, command: str, path: Path | None, sha: str) -> None:
        self.run_id, self.command, self.path, self.sha = run_id, command, path, sha
        self.rows = 0
        self.live = False  # set per case or set before its lines: did it send a request
        self.versions = {"marker_cutouts": load_prompt("marker_cutouts").version}

    def add(self, arm: str, case: str, metric: str, value: float, unit: str, **more) -> None:
        row = {
            "date": date.today().isoformat(),
            "commit": self.sha,
            "eval": EVAL,
            "run_id": self.run_id,
            "arm": arm,
            "provider": "openrouter" if arm == JEV else None,
            "case": case,
            "metric": metric,
            "value": float(value),
            "unit": unit,
            "prompt_versions": self.versions if arm == JEV else None,
            "command": self.command,
            "mode": "live" if self.live else "replay",
            **more,
        }
        if self.path is not None:
            append_result(row, self.path)
        self.rows += 1


def log_case(log: Logger, r: CaseResult) -> None:
    cid = r.case.id
    log.live = any(a.requests for a in r.arms)
    if r.skipped:
        for arm in (CODE, JEV):
            log.add(arm, cid, "skipped", 1, r.skipped)
        return
    if r.fit_check is not None:
        log.add(CODE, cid, "fit_check", r.fit_check, "m")
    if r.fit is not None:
        log.add(CODE, cid, "fit_scale", r.fit.scale, "scale")
        log.add(CODE, cid, "fit_turn", r.fit.turn_deg, "degrees")
        log.add(CODE, cid, "fit_kept", r.fit.kept, "share")
        log.add(CODE, cid, "fit_residual_mean", r.fit.residual_mean, "m")
        log.add(CODE, cid, "fit_residual_p90", r.fit.residual_p90, "m")
        if not r.fit.ok:
            log.add(CODE, cid, "fit_failed", 1, r.fit.reason)
    for a in r.arms:
        if a.arm == JEV:
            log.add(JEV, cid, "jev_requests", a.requests, "requests", cost_usd=a.cost_usd)
        if a.letter_mistake is not None:
            log.add(a.arm, cid, "letter_mistake", a.letter_mistake, "bool")
        if a.caught is not None:
            log.add(a.arm, cid, "letter_mistake_caught", a.caught, "bool")
        if a.arm == JEV and a.skipped:
            log.add(JEV, cid, "skipped", 1, a.skipped)
        if a.score is None:
            continue
        s = a.score
        extra = {"seconds": r.seconds} if a.arm == CODE else {}
        log.add(a.arm, cid, "wall_f1", s.walls.f1, "f1", **extra)
        log.add(a.arm, cid, "cover_f1", s.covers.f1, "f1")
        log.add(a.arm, cid, "opening_f1", s.openings.f1, "f1")
        for name, c in (("wall", s.walls), ("opening", s.openings), ("cover", s.covers)):
            for part in ("tp", "fn", "fp"):
                log.add(a.arm, cid, f"{name}_{part}", getattr(c, part), "count")
        if a.markers is not None:
            log.add(
                a.arm, cid, "marker_accuracy", sum(a.markers.values()) / len(a.markers), "share"
            )


def log_sets(log: Logger, results: Sequence[CaseResult]) -> None:
    for kind in KINDS:
        log.live = any(a.requests for r in results if r.case.kind == kind for a in r.arms)
        for arm in (CODE, JEV):
            t = totals(results, kind, arm)
            case = f"set:{kind}"
            if not any(r.case.kind == kind and not r.skipped for r in results):
                continue
            if t.count_failures or t.mistakes:
                log.add(arm, case, "count_failures", t.count_failures, "sketches")
                log.add(arm, case, "letter_mistakes", t.mistakes, "sketches")
                log.add(arm, case, "letter_mistakes_caught", t.caught, "sketches")
                if t.mistakes:
                    log.add(arm, case, "count_check_catch_rate", t.caught / t.mistakes, "share")
            if not t.scored:
                continue
            log.add(arm, case, "scored", t.scored, "sketches")
            bar = arm == JEV
            for metric, value in (("wall_f1", t.walls.f1), ("cover_f1", t.covers.f1)):
                extra = {"pass_bar": BAR_TEXT[metric], "passed": value >= BAR_F1} if bar else {}
                log.add(arm, case, metric, value, "f1", **extra)
            log.add(arm, case, "opening_f1", t.openings.f1, "f1")
            if t.marker_total:
                acc = t.marker_hits / t.marker_total
                extra = {"pass_bar": BAR_TEXT["marker_accuracy"], "passed": acc >= BAR_MARKERS}
                log.add(arm, case, "marker_accuracy", acc, "share", **(extra if bar else {}))


# ---------------------------------------------------------------------------------- report ----
def report(results: Sequence[CaseResult], run_id: str, missing_jev: int) -> str:
    lines = [
        f"# Sketch reading eval, {date.today().isoformat()}",
        "",
        f"Run `{run_id}`: how well the reader finds walls, covers and markers on "
        f"{sum(r.case.kind == 'generated' for r in results)} generated sketches and "
        f"{sum(r.case.kind == 'hand-drawn' for r in results)} hand-drawn maps, scored by the rule "
        "in [eval-matching](../decisions/eval-matching.md).",
        "",
    ]
    for kind in KINDS:
        mine = [r for r in results if r.case.kind == kind]
        if not mine:
            continue
        skipped = [r for r in mine if r.skipped]
        lines += [
            f"## {kind.capitalize()} ({len(mine) - len(skipped)} scored, {len(skipped)} skipped)",
            "",
        ]
        lines += [
            "| Arm | Wall F1 | Cover F1 | Opening F1 | Markers | Count failures | Mistakes caught |"
        ]
        lines += ["|---|---|---|---|---|---|---|"]
        for arm in (CODE, JEV):
            t = totals(results, kind, arm)
            if not t.scored:
                lines.append(f"| {arm} | not scored | | | | {t.count_failures} | |")
                continue
            markers = f"{t.marker_hits} of {t.marker_total}" if t.marker_total else "n/a"
            caught = f"{t.caught} of {t.mistakes}" if t.mistakes else "no mistakes"
            lines.append(
                f"| {arm} | {t.walls.f1:.3f} | {t.covers.f1:.3f} | {t.openings.f1:.3f} | {markers} "
                f"| {t.count_failures} | {caught} |"
            )
        lines.append("")
        if skipped:
            lines += ["Skipped: " + ", ".join(f"{r.case.id} ({r.skipped})" for r in skipped), ""]
    lines += [
        "## Per sketch",
        "",
        "| Sketch | Arm | Wall F1 | Cover F1 | Markers | Note |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        for a in r.arms:
            if a.score is None:
                lines.append(f"| {r.case.id} | {a.arm} | | | | {a.skipped} |")
                continue
            hit = sum(a.markers.values()) if a.markers else 0
            lines.append(
                f"| {r.case.id} | {a.arm} | {a.score.walls.f1:.2f} | {a.score.covers.f1:.2f} "
                f"| {hit} of {len(a.markers or {})} | {'; '.join(a.score.notes[:3])} |"
            )
    if missing_jev:
        lines += ["", f"The code + Jev arm has no recording for {missing_jev} sketches yet."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------ main ----
def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true", help="record the Jev answers that are missing")
    ap.add_argument("--only", nargs="*", default=[], help="cases whose name contains one of these")
    ap.add_argument("--kind", choices=KINDS, help="only generated or only hand-drawn")
    ap.add_argument("--no-log", action="store_true", help="print only; no log lines, no report")
    ap.add_argument("--run-id", help="default: sketch-reading-<date>-<time>, one per run")
    ap.add_argument("--photos", type=Path, default=PHOTOS)
    args = ap.parse_args(argv)
    cases = [*generated_cases(), *hand_cases(photos=args.photos)]
    cases = [c for c in cases if (not args.kind or c.kind == args.kind)]
    cases = [c for c in cases if not args.only or any(o in c.id for o in args.only)]
    run_id = args.run_id or default_run_id(EVAL)
    print(f"run {run_id}: {len(cases)} sketches", flush=True)
    jev = Jev(args.live, run_id)
    results = []
    for case in cases:
        results.append(run_case(case, jev))
        print(f"{case.id}: {summary(results[-1])}", flush=True)
    missing = sum(a.skipped == "not recorded" for r in results for a in r.arms)
    spent = sum(a.cost_usd for r in results for a in r.arms)
    requests = sum(a.requests for r in results for a in r.arms)
    if missing:
        print(
            f"Jev: no recording for {missing} sketches; --live records them: {missing} requests, "
            f"about ${missing * JEV_REQUEST_USD:.4f}"
        )
    if requests:
        print(f"Jev: {requests} live requests, ${spent:.4f}")
    if args.no_log:
        return 0
    command = "cd backend && uv run python -m app.evals.sketch_eval" + (
        " --live" if args.live else ""
    )
    log = Logger(run_id, command, RESULTS_PATH, commit())
    for r in results:
        log_case(log, r)
    log_sets(log, results)
    out = RESULTS_PATH.parents[0] / f"{date.today().isoformat()}-sketch-reading.md"
    out.write_text(report(results, run_id, missing))
    print(f"{log.rows} lines added to {RESULTS_PATH.name}; report {out.name}")
    return 0


def summary(r: CaseResult) -> str:
    if r.skipped:
        return f"skipped ({r.skipped})"
    parts = [] if r.fit_check is None else [f"fit check {r.fit_check:.3f} m"]
    if r.fit is not None:
        parts.append(
            f"fit scale {r.fit.scale:.2f} turn {r.fit.turn_deg:.1f} "
            f"residual {r.fit.residual_mean:.2f} m"
            + ("" if r.fit.ok else f" FAILED {r.fit.reason}")
        )
    for a in r.arms:
        if a.score is None:
            parts.append(f"{a.arm}: {a.skipped}")
        else:
            hit = sum(a.markers.values()) if a.markers else 0
            parts.append(
                f"{a.arm}: wall {a.score.walls.f1:.2f} cover {a.score.covers.f1:.2f} "
                f"markers {hit}/3"
            )
    return "; ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
