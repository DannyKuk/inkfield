"""The rule-cases eval: runs the rules' example-layout tests and logs the pass count per rule.

    cd backend && uv run python -m tests.eval_rule_cases [--run-id ID] [--no-log]

A case is one pytest item that builds a layout and checks a rule's answer. Known-wrong rows (strict
xfail) run as normal tests here, so they count as failed.
"""

import argparse
import datetime
import platform
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from app.evals.results import append_result, default_run_id

BACKEND = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).parent
RULES = range(1, 12)
EVAL = "rule-cases"
PASS_BAR = "every case passes"
COMMAND = "cd backend && uv run python -m tests.eval_rule_cases"

# Files where every test must be a case or be listed below as not one.
STRICT = ("test_rules_*.py", "test_rule9_*.py")
# Files with other tests too: only `test_rule<N>_` names count there.
NAME_ONLY = ("test_check_bounds.py",)

RULE_NAMED = re.compile(r"test_rule(\d+)_")
SPEED = re.compile(r"_fast|_in_seconds")
# Rule 9 files: every test is a case except these (checks of the test data and of internals).
RULE9_NOT_CASES = {
    "test_every_known_failure_names_a_case",
    "test_every_solid_edge_has_its_polygon_or_none",
}
# Rule 8's second check (the duel across X): its table and the result-text tests.
DUEL_CASES = {
    "test_the_case_table",
    "test_both_failing_names_both_and_keeps_the_long_line",
    "test_only_the_duel_failing_marks_the_duel_line",
    "test_only_the_long_line_failing_says_what_it_said_before",
    "test_both_passing_says_both",
    "test_the_longest_duel_line_runs_from_a_to_b_across_x_and_is_clear",
    "test_the_spots_still_counted_behind_the_2x2_cover_are_where_the_bots_die",
}
# The geometry layers under the rules (grid, sight, noise): tests of the parts, not of a rule.
GEOMETRY_FILES = re.compile(r"test_rules_(geometry|grid_\w+|sight_\w+)")
# The few tests in those files that check the rules' own answers: a case of each rule they run.
FLUSH = "test_rules_2_and_5_read_a_flush_marker_as_one_a_millimetre_off"
NOISE = "test_sight_rules_are_the_same_after_float_noise"
GEOMETRY_CASES = {
    ("test_rules_sight_flush", FLUSH): (2, 5),
    ("test_rules_sight_noise", NOISE): (2, 3, 5),
}
# Other tests in the rules' files that are not cases: registry, config, plumbing, timing.
NOT_CASES = {
    "test_check_runs_every_rule_in_order",
    "test_check_returns_results_in_rule_order_and_serialises",
    "test_config_loads_with_commented_thresholds",
    "test_config_has_timing_tables",
    "test_registry_has_rules_1_2_5",
    "test_registry_has_rules_3_and_11",
    "test_registry_has_rules_9_and_10",
    "test_rules_run_on_the_samples",
    "test_timing_rules_run_on_the_samples",
    "test_must_rules_fail_when_a_spawn_is_buried_in_cover",
    "test_two_buried_markers_use_the_plural",
    "test_main_routes_walk_each_spawn_to_x",
    "test_main_routes_are_none_when_x_is_sealed_off",
    "test_rules_7_and_8_share_one_set_of_routes",
    "test_sight_for_pairs_is_the_same_as_one_by_one",
    "test_random_maps_are_mostly_measurable",
    "test_scene_corners_and_lines_match_the_first_algorithm",
    "test_identical_walks_are_the_same_answer_and_the_first_route_wins_the_tie",
}


class Unclassified(Exception):
    pass


def classify(stem: str, func: str) -> tuple[int, ...]:
    """The rules a test is a case of (none for a part test); raises for an unplaced test."""
    named = RULE_NAMED.match(func)
    if SPEED.search(func):
        return ()
    if named and 1 <= int(named[1]) <= 11:
        return (int(named[1]),)
    if stem in {Path(n).stem for n in NAME_ONLY}:
        return ()
    if stem.startswith("test_rule9_"):
        return () if func in RULE9_NOT_CASES else (9,)
    if stem == "test_rules_duel" and func in DUEL_CASES:
        return (8,)
    if (stem, func) in GEOMETRY_CASES:
        return GEOMETRY_CASES[stem, func]
    if GEOMETRY_FILES.fullmatch(stem) or func in NOT_CASES:
        return ()
    raise Unclassified(f"{stem}::{func}")


def files() -> list[str]:
    found = {p for pattern in (*STRICT, *NAME_ONLY) for p in TESTS.glob(pattern)}
    return sorted(str(p.relative_to(BACKEND)) for p in found)


def parse(xml_path: Path) -> list[tuple[str, str, str]]:
    """(file stem, test function, outcome) per test; outcome is passed, failed or skipped."""
    out = []
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        if not case.get("classname"):
            continue  # a file that failed to import: see collection_errors
        stem = case.get("classname", "").split(".")[-1]
        func = (case.get("name") or "").split("[")[0]
        kinds = {child.tag for child in case}
        outcome = "passed"
        if kinds & {"failure", "error"}:
            outcome = "failed"
        elif "skipped" in kinds:
            outcome = "skipped"
        out.append((stem, func, outcome))
    return out


def collection_errors(xml_path: Path) -> list[str]:
    """Names of test files pytest could not import (an error entry with no class)."""
    found = ET.parse(xml_path).getroot().iter("testcase")
    return [c.get("name") or "?" for c in found if not c.get("classname")
            and {child.tag for child in c} & {"failure", "error"}]  # fmt: skip


def tally(results: Iterable[tuple[str, str, str]]) -> dict[int, Counter]:
    counts: dict[int, Counter] = {n: Counter() for n in RULES}
    for stem, func, outcome in results:
        for rule in classify(stem, func):
            counts[rule][outcome] += 1
    return counts


def run_pytest(xml_path: Path) -> int:
    cmd = [
        sys.executable, "-m", "pytest", "-q", "-n", "auto", "-p", "no:cacheprovider", "--runxfail",
        "-m", "not serial and not budget", f"--junitxml={xml_path}", *files(),
    ]  # fmt: skip
    return subprocess.run(cmd, cwd=BACKEND, check=False).returncode


def commit() -> str:
    cmd = ["git", "rev-parse", "--short=8", "HEAD"]
    done = subprocess.run(cmd, cwd=BACKEND, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def machine() -> str:
    return f"{platform.system()} {platform.machine()}"


def base_row(run_id: str, seconds: float, sha: str) -> dict:
    return {
        "date": datetime.date.today().isoformat(),
        "commit": sha,
        "eval": EVAL,
        "run_id": run_id,
        "arm": "rules",
        "machine": machine(),
        "unit": "cases",
        "pass_bar": PASS_BAR,
        "seconds": round(seconds, 1),
        "command": COMMAND,
        "mode": "replay",
    }


def failure_row(run_id: str, seconds: float, sha: str, why: str) -> dict:
    base = base_row(run_id, seconds, sha)
    return {**base, "case": "all", "metric": "run_failed", "value": 1, "unit": "bool",
            "passed": False, "command": f"{COMMAND} ({why})",
            "mode": "replay"}  # fmt: skip


def judge(code: int, xml_path: Path) -> tuple[dict[int, Counter] | None, str]:
    """The counts, or None and why the run is a failed one (no report, bad exit, import error)."""
    if not xml_path.exists():
        return None, "pytest wrote no report"
    if code not in (0, 1):
        return None, f"pytest exit code {code}"
    if broken := collection_errors(xml_path):
        return None, "collection error in " + ", ".join(broken[:3])
    try:
        return tally(parse(xml_path)), ""
    except Unclassified as error:
        return None, f"unplaced test {error}"


def rows(counts: dict[int, Counter], run_id: str, seconds: float, sha: str) -> list[dict]:
    base = base_row(run_id, seconds, sha)
    out = []
    for n, c in counts.items():
        total = c["passed"] + c["failed"]
        out.append({**base, "case": f"rule-{n}", "metric": "cases_passed", "value": c["passed"],
                    "passed": total > 0 and c["failed"] == 0})  # fmt: skip
        out.append({**base, "case": f"rule-{n}", "metric": "cases_total", "value": total,
                    "passed": total > 0})  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-id", default=default_run_id(EVAL), help="default: eval, date and time")
    ap.add_argument("--no-log", action="store_true", help="print the counts, write no lines")
    args = ap.parse_args(argv)
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = Path(tmp) / "junit.xml"
        code = run_pytest(xml_path)
        counts, why = judge(code, xml_path)
    seconds = time.monotonic() - started
    if counts is None:
        print(f"run failed: {why}", file=sys.stderr)
        if not args.no_log:
            append_result(failure_row(args.run_id, seconds, commit(), why))
        return 1
    for n, c in counts.items():
        print(f"rule {n:>2}: {c['passed']} of {c['passed'] + c['failed']} pass")
    if not args.no_log:
        for row in rows(counts, args.run_id, seconds, commit()):
            append_result(row)
        print(f"{len(counts) * 2} lines added to the log as {args.run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
