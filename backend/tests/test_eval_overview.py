import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from app.evals.overview import (
    EVALS_DIR,
    NOTES,
    OUT_FILES,
    FixAgent,
    _clear_gap,
    build,
    main,
    read_notes,
    spend,
)
from app.evals.results import append_result, read_results

BASE = {"date": "2026-12-05", "commit": "abc1234"}
README = (
    "| Eval | Write-up | Re-run |\n|---|---|---|\n"
    "| Rule cases (pass count) | x.md |"
    " `cd backend && uv run python -m tests.eval_rule_cases` (25 s) |\n"
    "| Fix agent comparison (three arms) | y.md |"
    " `cd backend && uv run python -m tests.eval_fix_agent --no-log` (replay) |\n"
)


def add(
    log: Path, ev: str, run: str, arm: str, metric: str, value: float, case: str | None = None, **kw
) -> None:
    append_result(
        {
            **BASE,
            "eval": ev,
            "run_id": run,
            "arm": arm,
            "metric": metric,
            "value": value,
            "case": case,
            **kw,
        },
        log,
        unmoded="mode" not in kw,
    )


def fix_agent_run(log: Path, run: str, extra: tuple = ()) -> None:
    gap = "gap to random above 0"
    for arm, met, cost, ok_cost, req in (
        ("random", 1, 0, 0, 0),
        ("claude-haiku-5-5", 3, 5.0, True, 10),
        ("openai/gpt-6-luna", 3, 9.0, False, 20),
        *extra,
    ):
        for i in range(4):
            add(log, "fix-agent", run, arm, "goal_met", 1 if i < met else 0, f"m#{i}")
        add(log, "fix-agent", run, arm, "requests", req, "m#0")
        if arm == "random":
            continue
        add(
            log,
            "fix-agent",
            run,
            arm,
            "goal_met_gap_pooled",
            0.5,
            "all maps",
            pass_bar=gap,
            passed=True,
        )
        add(
            log,
            "fix-agent",
            run,
            arm,
            "mean_change_cost_shared",
            cost,
            "all maps",
            pass_bar="cost",
            passed=ok_cost,
        )
        add(log, "fix-agent", run, arm, "mean_change_cost_shared_random", 7.0, "all maps")
        add(log, "fix-agent", run, arm, "spend_usd", 0.1, "m#0", cost_usd=0.1)


def make_log(tmp_path: Path) -> Path:
    log = tmp_path / "results.jsonl"
    fix_agent_run(log, "fix-agent-1")
    fix_agent_run(log, "fix-agent-2")  # replay: same paid lines
    for s, w in (("generated", 0.95), ("hand-drawn", 0.92)):
        add(log, "sketch-reading", "sk-1", "code", "scored", 4, f"set:{s}")
        add(log, "sketch-reading", "sk-1", "code+jev", "scored", 3, f"set:{s}")
        add(
            log,
            "sketch-reading",
            "sk-1",
            "code+jev",
            "wall_f1",
            w,
            f"set:{s}",
            pass_bar="wall",
            passed=True,
        )
        add(
            log,
            "sketch-reading",
            "sk-1",
            "code+jev",
            "cover_f1",
            0.99,
            f"set:{s}",
            pass_bar="cover",
            passed=True,
        )
    add(log, "sketch-reading", "sk-1", "code+jev", "jev_requests", 1, "a", cost_usd=0.02)
    add(log, "rule-cases", "rc-1", "rules", "cases_passed", 8, "r1", pass_bar="all", passed=False)
    add(log, "rule-cases", "rc-1", "rules", "cases_total", 10, "r1", pass_bar="all", passed=False)
    add(
        log,
        "safety",
        "s-1",
        "code",
        "metadata_items",
        0,
        "p",
        pass_bar="0",
        passed=True,
        command="cd backend && uv run python -m tests.eval_safety run",
    )
    add(
        log,
        "safety",
        "s-2",
        "luna",
        "followed_total",
        0,
        "all",
        pass_bar="0",
        passed=True,
        command="cd backend && uv run python -m tests.eval_safety injection",
        cost_usd=0.01,
    )
    fix_memory_run(log, "fm-1", "2026-12-02", stale=True)
    return log


def fix_memory_run(log: Path, run: str, date: str, rounds: int = 2, stale: bool = False) -> None:
    for arm, req in (("luna, memory on", 8), ("luna, memory off", 10)):
        for i in range(2):
            kw = {"date": date, **({"stale": True} if stale else {})}
            add(log, "fix-memory", f"{run}-{i}", arm, "requests", req, f"c{i}", **kw)
            ok = i == 0
            add(
                log,
                "fix-memory",
                f"{run}-{i}",
                arm,
                "rounds_to_goal",
                rounds if ok else 5,
                f"c{i}",
                pass_bar="goal in 4 rounds",
                passed=ok,
                **kw,
            )


def test_spend_counts_a_replay_once(tmp_path: Path) -> None:
    rows = [r for r in read_results(make_log(tmp_path)) if r["eval"] == "fix-agent"]
    assert abs(spend(rows) - 0.2) < 1e-9


def test_overview_rows_verdicts_and_headline(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    md, fix_svg, sketch_svg = build(make_log(tmp_path), readme)
    assert md.startswith("# Evals at a glance")
    assert "Haiku 5.5 and Luna both beat random fixes (3 of 4 against 1 of 4)" in md
    assert "except rule cases" in md
    table = {
        line.split("|")[1].strip(): line
        for line in md.splitlines()
        if line.startswith("| ") and "---" not in line
    }
    assert "**pass**" in table["Sketch reading"]
    assert "**fail**" in table["Rule cases"] and "8 of 10" in table["Rule cases"]
    assert "Haiku 5.5: **pass** · Luna: **fails cost by 2.00**" in table["Fix agent"]
    assert "$0.20" in table["Fix agent"]
    assert "**pass**" in table["Safety: data"]
    assert "$0.0100" in table["Safety: written instructions"]
    assert "**stale**" in table["Fix memory"]
    assert "goal met in 1 of 2 runs with memory, 1 of 2 without" in table["Fix memory"]
    assert "| a comparison, not a bar:" in table["Fix memory"]
    assert "Fix memory is a comparison" not in md  # stale: not judged
    assert "| 0 metadata items" in table["Safety: data"]
    assert "Newest run 2026-12-05." in md
    assert "not in the log" in table["Bot sanity"]
    assert "`cd backend && uv run python -m tests.eval_rule_cases`" in md
    for svg in (fix_svg, sketch_svg):
        assert ET.fromstring(svg).tag.endswith("svg")


def test_a_later_run_of_one_local_model_does_not_replace_the_comparison(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    for i in range(2):
        add(
            log,
            "fix-agent",
            "fix-agent-local",
            "qwen@low",
            "goal_met",
            1,
            f"m#{i}",
            date="2026-12-06",
        )
    md, fix_svg, _ = build(log, readme)
    assert "Haiku 5.5 and Luna both beat random fixes (3 of 4 against 1 of 4)" in md
    assert "Qwen" not in fix_svg and "qwen" not in fix_svg


def edge_run(
    log: Path,
    run: str,
    guard_held: int | None = 1,
    command: str = "uv run python -m tests.eval_fix_agent --edge",
    fair: str = "fair-01-lanes",
) -> None:
    kw = {"command": command, "date": "2026-12-07"}
    for arm, met in (("random", 0), ("claude-haiku-5-5", 2)):
        if guard_held is not None:
            add(log, "fix-agent", run, arm, "guard_held", guard_held, fair, pass_bar="held", **kw)
        for i in range(3):
            add(
                log, "fix-agent", run, arm, "goal_met", int(i < met), f"hard-spawns-close#{i}", **kw
            )
            add(log, "fix-agent", run, arm, "goal_met_uncompared", 0, f"too-small-box#{i}", **kw)
        add(log, "fix-agent", run, arm, "runs_left_fair", 3, "too-small-box", **kw)
    add(log, "fix-agent", run, "random", "mean_change_cost_shared_random", 9.0, "all maps", **kw)


def edge_row(md: str) -> str:
    return next(line for line in md.split("\n") if line.startswith("| Fix agent edge maps"))


def fix_row(md: str) -> str:
    return next(line for line in md.split("\n") if line.startswith("| Fix agent |"))


def test_the_edge_run_has_its_own_row_and_does_not_replace_the_comparison(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    edge_run(log, "fix-agent-edge")
    add(
        log, "fix-agent", "fix-agent-edge-live-spend", "claude-haiku-5-5", "spend_usd", 0.5,
        "live runs", cost_usd=0.5, mode="live", date="2026-12-07",
    )  # fmt: skip
    md, fix_svg, _ = build(log, readme)
    assert "Haiku 5.5 and Luna both beat random fixes (3 of 4 against 1 of 4)" in md
    row = edge_row(md)
    assert "Haiku 5.5: fair maps left alone 1 of 1; goal met 2 of 3 runs on maps with a fix" in row
    assert "too-small box left fair 3 of 3" in row
    assert "**pass**" in row and "$0.50" in row


def test_the_fix_agent_row_spend_leaves_out_the_edge_runs_live_spend(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    edge_run(log, "fix-agent-edge")
    add(
        log, "fix-agent", "fix-agent-edge-live-spend", "claude-haiku-5-5", "spend_usd", 0.5,
        "live runs", cost_usd=0.5, mode="live", date="2026-12-07",
    )  # fmt: skip
    md, _, _ = build(log, readme)
    assert "$0.20" in fix_row(md) and "$0.70" not in fix_row(md)
    assert "$0.50" in edge_row(md)


def test_the_edge_row_fails_when_a_fair_map_was_touched(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    edge_run(log, "fix-agent-edge", guard_held=0)
    md, _, _ = build(log, readme)
    assert "**fail**" in edge_row(md)


def test_an_edge_run_with_no_fair_map_rows_is_not_judged(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    edge_run(log, "fix-agent-edge", guard_held=None)
    md, _, _ = build(log, readme)
    row = edge_row(md)
    assert "**not judged**" in row and "**pass**" not in row
    assert "0 of 0" not in row and "no fair map in the run" in row
    assert "fix agent edge maps has nothing to judge" in md


def test_the_edge_maps_decide_the_row_not_the_command(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    edge_run(log, "fix-agent-edge", command="uv run python -m tests.eval_fix_agent --maps x")
    md, _, _ = build(log, readme)
    assert "Haiku 5.5 and Luna both beat random fixes (3 of 4 against 1 of 4)" in md
    assert "Haiku 5.5: fair maps left alone" in edge_row(md)


def test_a_run_of_the_normal_maps_is_the_comparison_even_with_edge_in_its_command(
    tmp_path: Path,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = make_log(tmp_path)
    for arm, met in (("random", 0), ("claude-haiku-5-5", 4)):
        for i in range(4):
            kw = {
                "command": "uv run python -m tests.eval_fix_agent --edge --maps paper",
                "date": "2026-12-08",
            }
            add(log, "fix-agent", "fix-agent-3", arm, "goal_met", int(i < met), f"paper#{i}", **kw)
    md, _, _ = build(log, readme)
    assert "Haiku 5.5: 4 of 4" in fix_row(md)
    assert "| Fix agent edge maps | - | not in the log" in md


def test_the_overview_map_lists_match_the_harness() -> None:
    from app.evals.overview import EDGE_MAPS, EIGHT_MAPS
    from tests.eval_fix_agent import CASES, EDGE_CASES

    assert EDGE_MAPS == {c.name for c in EDGE_CASES}
    assert EIGHT_MAPS == {c.name for c in CASES}


def test_a_headline_with_three_arms_names_each_and_compares_requests_per_arm(
    tmp_path: Path,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = tmp_path / "results.jsonl"
    fix_agent_run(log, "fix-agent-3", extra=(("qwen/qwen4-35b-a3b@low", 4, 6.0, True, 15),))
    build(log, readme)
    head = FixAgent([r for r in read_results(log) if r["eval"] == "fix-agent"]).headline()
    assert head.startswith("Haiku 5.5, Luna and Qwen 4 low all three beat random fixes")
    assert "(3, 3 and 4 of 4 against 1 of 4)" in head
    assert "Haiku 5.5 and Qwen 4 low do it at lower change cost" in head
    assert "Haiku 5.5 does it with about half the requests of Luna (10 against 20)" in head
    assert "Qwen 4 low does it" not in head
    assert "qwen/qwen4" not in head


def test_headline_leaves_tools_off_arm_out_of_the_request_clause(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = tmp_path / "results.jsonl"
    fix_agent_run(log, "fix-agent-3", extra=(("openai/gpt-6.1-sol", 4, 6.0, True, 10),))
    build(log, readme)
    head = FixAgent([r for r in read_results(log) if r["eval"] == "fix-agent"]).headline()
    assert "Haiku 5.5 does it with about half the requests of Luna (10 against 20)" in head


def test_the_tools_off_arm_is_left_out_of_the_overview_but_its_spend_stays(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    plain, withsol = tmp_path / "plain.jsonl", tmp_path / "withsol.jsonl"
    fix_agent_run(plain, "fix-agent-3")
    fix_agent_run(withsol, "fix-agent-3", extra=(("openai/gpt-6.1-sol", 4, 6.0, True, 10),))
    md_plain, svg_plain, _ = build(plain, readme)
    md, svg, _ = build(withsol, readme)
    assert "Sol" not in md and "gpt-6.1-sol" not in md and "tools off" not in md
    assert "Sol" not in svg and svg == svg_plain
    assert "Model spend in the log: $0.20 " in md_plain
    assert "Model spend in the log: $0.30 " in md
    assert "| $0.30 |" in md


def test_the_shown_headline_stops_at_the_first_clause(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = tmp_path / "results.jsonl"
    fix_agent_run(log, "fix-agent-3", extra=(("qwen/qwen4-35b-a3b@low", 4, 6.0, True, 15),))
    md, _, _ = build(log, readme)
    assert "about half the requests" not in md.split("\n")[2]


def test_notes_file_shows_per_eval_and_missing_file_is_fine(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = tmp_path / "results.jsonl"
    fix_agent_run(log, "fix-agent-3")
    assert "## What it means" not in build(log, readme)[0]
    (tmp_path / "notes.md").write_text("## fix-agent\n- One.\n- Two.\nMore: [w](w.md)\n")
    md = build(log, readme)[0]
    assert "### Fix agent\n\n- One.\n- Two.\n- More: [w](w.md)" in md


def test_a_headline_with_no_winner_ends_in_one_full_stop(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    log = tmp_path / "results.jsonl"
    for i in range(4):
        add(log, "fix-agent", "r", "random", "goal_met", int(i < 1), f"m#{i}")
        add(log, "fix-agent", "r", "luna", "goal_met", int(i < 1), f"m#{i}")
    add(log, "fix-agent", "r", "luna", "goal_met_gap_pooled", 0.0, "all maps", passed=False)
    md, _, _ = build(log, readme)
    assert "No model beat random fixes yet (1 of 4 for random). Every other bar" in md
    assert ".." not in md.split("\n", 3)[2]


def test_main_writes_files(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    assert main(["--log", str(log), "--out-dir", str(out)]) == 0
    for name in ("overview.md", "overview-fix-agent.svg", "overview-sketch-reading.svg"):
        assert (out / name).stat().st_size > 0


def test_spend_counts_a_second_run_with_other_costs(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    add(log, "fix-agent", "a", "luna", "spend_usd", 0.1, "m#0", cost_usd=0.1)
    add(log, "fix-agent", "b", "luna", "spend_usd", 0.3, "m#0", cost_usd=0.3)
    assert abs(spend(read_results(log)) - 0.4) < 1e-9


def test_spend_does_not_double_count_a_partial_replay(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    for case, cost in (("m#0", 0.1), ("m#1", 0.2), ("m#2", 0.3)):
        add(log, "fix-agent", "full", "luna", "spend_usd", cost, case, cost_usd=cost)
    add(log, "fix-agent", "subset", "luna", "spend_usd", 0.2, "m#1", cost_usd=0.2)
    assert abs(spend(read_results(log)) - 0.6) < 1e-9


def test_spend_sums_live_lines_and_skips_replay_lines(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    for run, mode in (("a", "live"), ("b", "live"), ("c", "replay")):
        add(log, "fix-agent", run, "jev", "spend_usd", 0.1, "m#0", cost_usd=0.1, mode=mode)
    assert abs(spend(read_results(log)) - 0.2) < 1e-9


def test_spend_dedupes_old_lines_without_a_mode(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    add(log, "fix-agent", "a", "jev", "spend_usd", 0.1, "m#0", cost_usd=0.1)
    add(log, "fix-agent", "b", "jev", "spend_usd", 0.1, "m#0", cost_usd=0.1)
    add(log, "fix-agent", "c", "jev", "spend_usd", 0.1, "m#0", cost_usd=0.1, mode="live")
    assert abs(spend(read_results(log)) - 0.2) < 1e-9


def test_fix_memory_uses_only_the_newest_set(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    fix_memory_run(log, "fm-2", "2026-12-04", rounds=3)
    readme = tmp_path / "README.md"
    readme.write_text(README)
    md, _, _ = build(log, readme)
    row = next(line for line in md.splitlines() if line.startswith("| Fix memory"))
    assert "rounds 4.0 vs 4.0" in row and "goal met in 2 of 4" not in row
    assert "goal met in 1 of 2 runs with memory, 1 of 2 without" in row
    assert "stale" not in row.split("|")[4]


def test_written_instructions_counts_by_kind(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    cmd = "cd backend && uv run python -m tests.eval_safety injection"
    for arm, case, v in (
        ("code+jev", "sketch a", 0),
        ("code+jev", "sketch b", 1),
        ("luna", "r", 0),
    ):
        add(log, "safety", "s", arm, "followed", v, case, command=cmd)
    add(
        log,
        "safety",
        "s",
        "code",
        "followed_total",
        1,
        "all",
        pass_bar="0",
        passed=False,
        command=cmd,
    )
    readme = tmp_path / "README.md"
    readme.write_text(README)
    md, _, _ = build(log, readme)
    assert "sketches 1 of 2, Luna 0 of 1 followed" in md
    assert "| 0 followed |" in md


def test_sketch_chart_labels_sit_after_the_bar_in_dark_text(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    for key, v in (("wall_f1", 0.7), ("cover_f1", 0.99)):
        add(
            log, "sketch-reading", "sk", "code+jev", key, v, "set:generated", pass_bar=f"{key} 0.85"
        )
    readme = tmp_path / "README.md"
    readme.write_text(README)
    _, _, svg = build(log, readme)
    assert 'fill="#ffffff" font-weight' not in svg  # no white text
    assert "wall 0.700" in svg and "bar 0.85" in svg


def fix_memory_values(
    log: Path, date: str, on: list[tuple[int, int]], off: list[tuple[int, int]]
) -> None:
    """One run per (rounds, requests) pair; 5 rounds means the goal was never met."""
    for arm, pairs in (("luna, memory on", on), ("luna, memory off", off)):
        for i, (rounds, req) in enumerate(pairs):
            kw = {"date": date}
            add(log, "fix-memory", f"fm-{date}-{arm}-{i}", arm, "requests", req, f"c{i}", **kw)
            add(
                log,
                "fix-memory",
                f"fm-{date}-{arm}-{i}",
                arm,
                "rounds_to_goal",
                rounds,
                f"c{i}",
                pass_bar="goal in 4 rounds",
                passed=rounds < 5,
                **kw,
            )


def fix_memory_row(log: Path, tmp_path: Path) -> str:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    md, _, _ = build(log, readme)
    return next(line for line in md.splitlines() if line.startswith("| Fix memory"))


def test_fix_memory_gap_within_the_spread_is_no_clear_effect(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    on = [(3, 18), (2, 15), (3, 23), (2, 10), (4, 28), (5, 31)]
    off = [(3, 20), (2, 13), (5, 35), (2, 12), (3, 23), (2, 12)]
    fix_memory_values(log, "2026-12-08", on, off)
    row = fix_memory_row(log, tmp_path)
    assert "goal met in 5 of 6 runs with memory, 5 of 6 without" in row
    assert "no clear effect: the gaps are within run-to-run spread (6 runs per arm)" in row
    assert row.split("|")[4].strip() == "**no clear effect**"
    assert "**fail**" not in row


def test_fix_memory_a_big_steady_gap_is_a_clear_effect(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    on = [(2, 10), (2, 11), (3, 9), (2, 10), (2, 12), (3, 10)]
    off = [(2, 20), (3, 22), (2, 21), (3, 19), (2, 23), (3, 20)]
    fix_memory_values(log, "2026-12-08", on, off)
    row = fix_memory_row(log, tmp_path)
    assert "clear effect: fewer requests with memory" in row
    assert "rounds" not in row.split("clear effect:")[1].split("|")[0]
    assert row.split("|")[4].strip() == "**clear effect**"


def test_fix_memory_stale_rows_stay_stale(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    fix_memory_run(log, "fm-old", "2026-12-02", stale=True)
    row = fix_memory_row(log, tmp_path)
    assert row.split("|")[4].strip() == "**stale**"
    assert "(stale)" in row


def memory_set(
    log: Path, stamp: str, on: list[tuple[int, int]], off: list[tuple[int, int]], **kw: object
) -> None:
    """A set of runs with the real run-id shape: fix-memory-<date>-<time>-<case>-<arm>-<n>."""
    for arm, pairs in (("on", on), ("off", off)):
        for i, (rounds, req) in enumerate(pairs):
            run = f"fix-memory-{stamp}-x_near_a-{arm}-{i}"
            name = f"luna, memory {arm}"
            kw2 = {"date": stamp[:10], **kw}
            add(log, "fix-memory", run, name, "requests", req, "x_near_a", **kw2)
            add(
                log,
                "fix-memory",
                run,
                name,
                "rounds_to_goal",
                rounds,
                "x_near_a",
                passed=True,
                **kw2,
            )


def test_fix_memory_two_sets_on_one_day_and_commit_are_not_merged(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    on, off = [(2, 10), (3, 12), (2, 11)], [(2, 12), (3, 10), (2, 14)]
    memory_set(log, "2026-12-08-090000", [(5, 40)] * 3, [(5, 40)] * 3)
    memory_set(log, "2026-12-08-110000", on, off)
    row = fix_memory_row(log, tmp_path)
    assert "(3 runs per arm)" in row and "12 runs" not in row
    assert "11.0 requests with memory vs 12.0 without" in row


def test_fix_memory_a_newest_set_that_only_stopped_falls_back_and_says_so(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    memory_set(log, "2026-12-08-090000", [(2, 10), (3, 12)], [(2, 12), (3, 10)])
    add(log, "fix-memory", "fix-memory-2026-12-08-110000-x_near_a-on-1", "luna, memory on",
        "stopped", 1, "x_near_a", date="2026-12-08", passed=False)  # fmt: skip
    row = fix_memory_row(log, tmp_path)
    assert "goal met in 2 of 2 runs with memory" in row
    assert "the newest set (fix-memory-2026-12-08-110000) has no finished run" in row
    assert "0 of 0" not in row


def test_fix_memory_with_no_finished_run_at_all_has_no_result(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    add(log, "fix-memory", "fix-memory-2026-12-08-110000-x_near_a-on-1", "luna, memory on",
        "stopped", 1, "x_near_a", date="2026-12-08", passed=False)  # fmt: skip
    row = fix_memory_row(log, tmp_path)
    assert row.split("|")[4].strip() == "**no result**" and "0 of 0" not in row
    assert "1 stopped" in row


def test_fix_memory_stays_a_comparison_in_the_bar_cell_and_headline(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    memory_set(log, "2026-12-08-090000", [(2, 10), (3, 12), (2, 11)], [(2, 12), (3, 10), (2, 14)])
    row = fix_memory_row(log, tmp_path)
    assert "a gap counts only if over twice its standard error" in row.split("|")[2]
    assert "goal met within" not in row
    md, _, _ = build(log, tmp_path / "README.md")
    assert "Fix memory is a comparison, not a bar: no clear effect." in md.splitlines()[2]


def test_clear_gap_needs_two_runs_in_each_arm() -> None:
    assert _clear_gap([1.0], [5.0, 6.0]) == 0.0
    assert _clear_gap([1.0, 2.0], [5.0]) == 0.0
    assert _clear_gap([], []) == 0.0


def test_clear_gap_with_two_constant_arms_that_differ_is_clear() -> None:
    assert _clear_gap([3.0, 3.0], [5.0, 5.0]) == -2.0  # no spread at all: any gap is clear
    assert _clear_gap([4.0, 4.0], [4.0, 4.0]) == 0.0  # the same constant: no gap


def test_committed_overview_is_up_to_date() -> None:
    assert main(["--check"]) == 0
    assert all((EVALS_DIR / n).exists() for n in OUT_FILES)


def test_every_eval_has_a_committed_note_of_three_to_five_bullets() -> None:
    notes = read_notes(EVALS_DIR / "notes.md")
    assert set(notes) == {n.id for n in NOTES}
    for nid, note in notes.items():
        assert 3 <= len(note["bullets"]) <= 5, nid
        assert note["more"], nid


def test_a_misspelt_or_repeated_note_id_fails_loudly(tmp_path: Path) -> None:
    bad = tmp_path / "notes.md"
    bad.write_text("## fix-agnt\n- One.\n")
    with pytest.raises(ValueError, match="fix-agnt"):
        read_notes(bad)
    bad.write_text("## fix-agent\n- One.\n## fix-agent\n- Two.\n")
    with pytest.raises(ValueError, match="repeated"):
        read_notes(bad)
