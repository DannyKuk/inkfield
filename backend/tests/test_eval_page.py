import json
import math
from pathlib import Path
from typing import Any

from app.evals.eval_page import (
    OUT_FILE,
    PLACEHOLDER,
    QWEN,
    Page,
    _tie_note,
    build,
    build_data,
    main,
)
from app.evals.overview import EVALS_DIR
from app.evals.results import read_results

EDGE_CMD = "cd backend && uv run python -m tests.eval_fix_agent --edge"


def row(
    ev: str, run: str, arm: str, metric: str, value: float, case: str | None = None, **kw: Any
) -> dict[str, Any]:
    base = {
        "date": "2026-12-07",
        "commit": "abc1234",
        "eval": ev,
        "run_id": run,
        "arm": arm,
        "provider": None,
        "machine": None,
        "case": case,
        "metric": metric,
        "value": value,
        "unit": None,
        "pass_bar": None,
        "passed": None,
        "cost_usd": None,
        "cached_tokens": None,
        "seconds": None,
        "prompt_versions": None,
        "command": EDGE_CMD,
        "backfilled": None,
    }
    return {**base, **kw}


def edge_rows(run: str = "fix-agent-edge", date: str = "2026-12-07") -> list[dict[str, Any]]:
    """Random and Haiku on one fair map and the hard map, 3 runs each."""
    out = []
    for arm, hard in (("random", 0), ("claude-haiku-5-5", 2)):
        for i in (1, 2, 3):
            out.append(
                row(
                    "fix-agent", run, arm, "goal_met_uncompared", 1, f"fair-01-lanes#{i}", date=date
                )
            )
            out.append(
                row(
                    "fix-agent",
                    run,
                    arm,
                    "goal_met",
                    1 if i <= hard else 0,
                    f"hard-spawns-close#{i}",
                    date=date,
                )
            )
        out.append(
            row(
                "fix-agent",
                run,
                arm,
                "guard_held",
                1,
                "fair-01-lanes",
                date=date,
                pass_bar="no change on a fair map",
                passed=True,
            )
        )
    return out


def qwen_rows(run: str, hits: int = 1) -> list[dict[str, Any]]:
    out = []
    for i in (1, 2, 3):
        out.append(row("fix-agent", run, QWEN, "goal_met_uncompared", 1, f"fair-01-lanes#{i}"))
        out.append(
            row("fix-agent", run, QWEN, "goal_met", 1 if i <= hits else 0, f"hard-spawns-close#{i}")
        )
    return out


def all_strings(x: Any) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in all_strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in all_strings(v)]
    return []


def test_committed_page_is_up_to_date() -> None:
    assert main(["--check"]) == 0
    assert (EVALS_DIR / OUT_FILE).exists()


def test_check_fails_on_a_stale_page(tmp_path: Path) -> None:
    out = tmp_path / OUT_FILE
    out.write_text("old", encoding="utf-8")
    assert main(["--check", "--out-dir", str(tmp_path)]) == 1
    assert main(["--out-dir", str(tmp_path)]) == 0
    assert main(["--check", "--out-dir", str(tmp_path)]) == 0


def test_edge_table_shows_qwenx_until_qwen_has_rows() -> None:
    edge = Page(edge_rows()).edge_data()
    assert edge
    assert edge["arms"][-1] == "Qwen 4"
    assert [t["cells"][-1]["k"] for t in edge["table"]] == [PLACEHOLDER, PLACEHOLDER]
    assert edge["sums"] == [0, 2, PLACEHOLDER]
    assert f"Qwen 4 (local): {PLACEHOLDER} of 3 runs" in edge["notes"][-1]


def test_qwen_rows_from_a_run_without_random_replace_qwenx() -> None:
    rows = edge_rows() + qwen_rows("fix-agent-qwen-edge", hits=1)
    edge = Page(rows).edge_data()
    assert edge
    assert [(c["k"], c["of"]) for c in [t["cells"][-1] for t in edge["table"]]] == [(3, 3), (1, 3)]
    assert edge["sums"] == [0, 2, 1]
    assert PLACEHOLDER not in json.dumps(edge, default=str)
    assert "Qwen 4 (local): 1 of 3 runs" in edge["notes"][-1]


def test_qwen_with_only_some_maps_keeps_qwenx_for_the_rest() -> None:
    rows = edge_rows() + [r for r in qwen_rows("q") if r["case"].startswith("fair-")]
    edge = Page(rows).edge_data()
    assert edge
    assert [t["cells"][-1]["k"] for t in edge["table"]] == [3, PLACEHOLDER]
    assert edge["sums"][-1] == PLACEHOLDER


def test_the_tools_off_sol_arm_is_left_out_but_its_lines_stay() -> None:
    rows = read_results()
    assert any(r["arm"] == "openai/gpt-6.1-sol" for r in rows)
    data = build_data(rows)
    names = [a["name"] for a in data["fix"]["arms"]]
    assert "Sol" in names and not any("tools off" in n for n in names)
    assert all("tools off" not in s for s in all_strings(data))


def test_real_page_has_no_broken_values_and_qwenx_only_in_the_edge_part() -> None:
    data = build_data(read_results())
    for s in all_strings(data):
        assert not any(bad in s for bad in ("None", "nan", "undefined", "null")), s
    for part in ("fix", "local", "sketch", "rules", "safety", "memory"):
        assert PLACEHOLDER not in json.dumps(data[part]), part
    assert PLACEHOLDER not in json.dumps(data["score"] + data["figs"] + [data["title"]])
    for part in data.values():
        if isinstance(part, float):
            assert not math.isnan(part)


def test_the_page_draws_every_section_from_the_log() -> None:
    data = build_data(read_results())
    assert all(data[k] for k in ("fix", "edge", "local", "sketch", "rules", "safety", "memory"))
    assert len(data["score"]) == 8
    assert len(data["fix"]["arms"][0]) and data["fix"]["n"] == 24
    assert [a["met"] for a in data["fix"]["arms"] if a["random"]] == [11]


def test_a_tie_says_what_it_means_and_a_spread_says_the_gap() -> None:
    tie = _tie_note([23, 23, 24, 24], 24)
    assert "tie" in tie and "not proof" in tie
    assert "tie" not in _tie_note([10, 24], 24)
    assert "14 runs" in _tie_note([10, 24], 24)


def test_log_text_cannot_break_out_of_the_page(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    evil = "</script><script>alert(1)</script>"
    rows = [
        row(
            "bot-sanity",
            "bot-1",
            "bots",
            "share_spawn_a",
            50,
            evil,
            pass_bar="all three shares within 45-55 %",
            passed=True,
        ),
        row("rule-cases", "rule-1", "rules", "cases_total", 5, "rule-1"),
        row("rule-cases", "rule-1", "rules", "cases_passed", 5, "rule-1", passed=True),
    ]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    html = build(log)
    assert "alert(1)" in html
    assert "<script>alert" not in html and "</script><script" not in html
    assert html.count("<script>") == 1
