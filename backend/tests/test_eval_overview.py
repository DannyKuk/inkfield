import datetime
import xml.etree.ElementTree as ET
from pathlib import Path

from app.evals.overview import build, main, spend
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
    )


def fix_agent_run(log: Path, run: str) -> None:
    gap = "gap to random above 0"
    for arm, met, cost, ok_cost, req in (
        ("random", 1, 0, 0, 0),
        ("claude-haiku-5-5", 3, 5.0, True, 10),
        ("openai/gpt-6-luna", 3, 9.0, False, 20),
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
    add(log, "fix-memory", "fm-1", "luna, memory on", "requests", 8, "a", stale=True)
    add(log, "fix-memory", "fm-1", "luna, memory off", "requests", 10, "a", stale=True)
    return log


def test_spend_counts_a_replay_once(tmp_path: Path) -> None:
    rows = [r for r in read_results(make_log(tmp_path)) if r["eval"] == "fix-agent"]
    assert abs(spend(rows) - 0.2) < 1e-9


def test_overview_rows_verdicts_and_headline(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README)
    md, fix_svg, sketch_svg = build(make_log(tmp_path), readme, datetime.date(2026, 12, 6))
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
    assert "**pass**" in table["Fix agent"] and "$0.20" in table["Fix agent"]
    assert "**pass**" in table["Safety: data"]
    assert "$0.0100" in table["Safety: written instructions"]
    assert "**stale**" in table["Fix memory"]
    assert "not in the log" in table["Bot sanity"]
    assert "`cd backend && uv run python -m tests.eval_rule_cases`" in md
    for svg in (fix_svg, sketch_svg):
        assert ET.fromstring(svg).tag.endswith("svg")


def test_main_writes_files(tmp_path: Path) -> None:
    log = make_log(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    assert main(["--log", str(log), "--out-dir", str(out)]) == 0
    for name in ("overview.md", "overview-fix-agent.svg", "overview-sketch-reading.svg"):
        assert (out / name).stat().st_size > 0
