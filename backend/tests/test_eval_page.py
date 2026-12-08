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
from app.evals.overview import EVALS_DIR, read_notes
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


SOL = "openai/gpt-6.1-sol, round $0.5"
HAIKU = "claude-haiku-5-5"
EDGE_RUN = "fix-agent-2026-12-07-edge"
GPU_HOST = "user PC, 24 GB GPU, via LM Link"


def edge_rows(
    run: str = "fix-agent-edge",
    date: str = "2026-12-07",
    hard: dict[str, int] | None = None,
    mid: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Each arm on one fair map and the hard map (and a two-problem map if `mid`), 3 runs each."""
    out = []
    for arm, hits in (hard or {"random": 0, HAIKU: 2}).items():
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
                    1 if i <= hits else 0,
                    f"hard-spawns-close#{i}",
                    date=date,
                )
            )
            if mid:
                out.append(
                    row(
                        "fix-agent",
                        run,
                        arm,
                        "goal_met",
                        1 if i <= mid[arm] else 0,
                        f"two-no-cover-a-sealed-room#{i}",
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


def qwen_rows(
    run: str, hits: int = 1, repeats: int = 3, mid: int | None = None, fair: bool = True
) -> list[dict[str, Any]]:
    """Qwen's lines for the edge maps, as replayed rows with the model host in `machine`."""
    out = []
    kw: dict[str, Any] = {"mode": "replay", "machine": GPU_HOST}
    for i in range(1, repeats + 1):
        if fair:
            out.append(
                row("fix-agent", run, QWEN, "goal_met_uncompared", 1, f"fair-01-lanes#{i}", **kw)
            )
        hit = 1 if i <= hits else 0
        out.append(row("fix-agent", run, QWEN, "goal_met", hit, f"hard-spawns-close#{i}", **kw))
        if mid is not None:
            hit = 1 if i <= mid else 0
            out.append(
                row(
                    "fix-agent", run, QWEN, "goal_met", hit, f"two-no-cover-a-sealed-room#{i}", **kw
                )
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


SOL_ALONE = {"random": 0, HAIKU: 0, SOL: 3}


def test_qwen_rows_inside_the_edge_run_replace_qwenx() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + qwen_rows(EDGE_RUN, hits=1)
    edge = Page(rows).edge_data()
    assert edge
    assert [(c["k"], c["of"]) for c in [t["cells"][-1] for t in edge["table"]]] == [(3, 3), (1, 3)]
    assert edge["sums"] == [0, 0, 3, 1] and edge["q_have"]
    assert PLACEHOLDER not in json.dumps(edge, default=str)


def test_title_and_notes_speak_about_the_other_arms_while_qwen_is_qwenx() -> None:
    edge = Page(edge_rows(EDGE_RUN, hard=SOL_ALONE)).edge_data()
    assert edge and not edge["q_have"]
    assert edge["title"].endswith("only Sol fixes the hard map")
    assert any("Sol 3 of 3, the rest 0 of 3" in n for n in edge["notes"])
    assert f"Qwen 4 (local): {PLACEHOLDER} of 3 runs" in edge["notes"][-1]


def test_qwen_that_misses_the_hard_map_leaves_sol_alone_in_the_title() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + qwen_rows(EDGE_RUN, hits=0)
    edge = Page(rows).edge_data()
    assert edge
    assert edge["title"].endswith("only Sol fixes the hard map")
    assert any("Sol 3 of 3, the rest 0 of 3" in n for n in edge["notes"])


def test_qwen_that_also_fixes_the_hard_map_is_not_left_out_of_the_winners() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + qwen_rows(EDGE_RUN, hits=3)
    edge = Page(rows).edge_data()
    assert edge
    assert "only" not in edge["title"] and "hard map" not in edge["title"]
    assert any("Sol and Qwen 4 3 of 3, the rest 0 of 3" in n for n in edge["notes"])


def test_qwen_that_half_fixes_the_hard_map_is_named_in_the_notes() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + qwen_rows(EDGE_RUN, hits=1)
    edge = Page(rows).edge_data()
    assert edge
    assert edge["title"].endswith("Sol fixes the hard map most often")
    assert any("Haiku 5.5 0 of 3, Qwen 4 1 of 3" in n for n in edge["notes"])


def test_qwen_far_from_the_others_breaks_the_tie_and_the_beat_random_note() -> None:
    mid = {"random": 0, HAIKU: 2, SOL: 2}
    base = edge_rows(EDGE_RUN, hard=SOL_ALONE, mid=mid)
    without = Page(base).edge_data()
    assert without and "tie, never more than one run apart (3 runs a map" in without["notes"][0]
    assert without["notes"][0].endswith("and all beat random.")
    edge = Page(base + qwen_rows(EDGE_RUN, hits=1, mid=0)).edge_data()
    assert edge
    assert "differ by up to 2 runs a map" in edge["notes"][0]
    assert edge["notes"][0].endswith("and not all beat random.")


def test_partial_qwen_repeats_do_not_read_as_complete() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + qwen_rows(EDGE_RUN, hits=3, repeats=2)
    edge = Page(rows).edge_data()
    assert edge and not edge["q_have"]
    assert [t["cells"][-1]["k"] for t in edge["table"]] == [PLACEHOLDER, PLACEHOLDER]
    assert edge["sums"][-1] == PLACEHOLDER
    assert edge["title"].endswith("only Sol fixes the hard map")
    assert f"Qwen 4 (local): {PLACEHOLDER} of 3 runs" in edge["notes"][-1]
    assert build_data(rows)["qwen_pending"] is True


def test_qwen_with_one_complete_and_one_partial_map_shows_only_the_complete_one() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + [
        r for r in qwen_rows(EDGE_RUN, hits=3) if "#3" not in r["case"] or "fair" in r["case"]
    ]
    edge = Page(rows).edge_data()
    assert edge
    assert [t["cells"][-1]["k"] for t in edge["table"]] == [3, PLACEHOLDER]


def test_qwen_run_count_is_its_own_not_the_first_arms() -> None:
    rows = edge_rows(EDGE_RUN, hard=SOL_ALONE) + qwen_rows(EDGE_RUN, hits=1, repeats=4)
    edge = Page(rows).edge_data()
    assert edge and edge["q_have"]
    assert [c["of"] for c in [t["cells"][-1] for t in edge["table"]]] == [4, 4]
    assert "Qwen 4 (local): 1 of 4 runs" in edge["notes"][-1]
    assert edge["sum_label"].endswith("(3 runs)")


def fix_rows(costs: dict[str, float], random_cost: float = 7.87, gpu: str = GPU_HOST) -> list[Any]:
    """A comparison run on the eight maps: random and each model, with the bars' verdicts."""
    out = []
    for arm in ("random", *costs):
        kw: dict[str, Any] = {"machine": gpu} if arm == QWEN else {}
        for i in (1, 2, 3):
            hit = 1 if arm != "random" or i == 1 else 0
            out.append(row("fix-agent", "fix-1", arm, "goal_met", hit, f"paper#{i}", **kw))
    for arm, cost in costs.items():
        kw = {"machine": gpu} if arm == QWEN else {}
        out.append(row("fix-agent", "fix-1", arm, "goal_met_gap_pooled", 0.5, passed=True, **kw))
        ok = cost <= random_cost
        out.append(row("fix-agent", "fix-1", arm, "mean_change_cost_shared", cost, passed=ok, **kw))
    out.append(row("fix-agent", "fix-1", "random", "mean_change_cost_shared_random", random_cost))
    return [{**r, "command": "cd backend && uv run python -m tests.eval_fix_agent"} for r in out]


def test_fix_chip_is_amber_only_when_every_miss_is_a_cost_tie() -> None:
    fix = Page(fix_rows({"openai/gpt-6-luna": 7.91, HAIKU: 7.0})).fix_data()
    assert fix
    assert fix["chip"] == {"cls": "near", "text": "pass · Luna's cost 0.04 over"}
    both = Page(fix_rows({"openai/gpt-6-luna": 7.91, HAIKU: 7.92})).fix_data()
    assert both
    assert both["chip"]["text"] == "pass · Luna's cost 0.04 and Haiku 5.5's cost 0.05 over"


def test_fix_chip_fails_and_names_every_arm_over_the_tie_threshold() -> None:
    fix = Page(fix_rows({"openai/gpt-6-luna": 7.91, HAIKU: 8.5})).fix_data()
    assert fix
    assert fix["chip"]["cls"] == "fail"
    assert "Haiku 5.5: fails cost by 0.63" in fix["chip"]["text"]
    assert "Luna: fails cost by 0.04" in fix["chip"]["text"]
    ok = Page(fix_rows({HAIKU: 7.0})).fix_data()
    assert ok and ok["chip"]["cls"] == "pass"


def test_the_local_gpu_comes_from_the_log() -> None:
    fix = Page(fix_rows({QWEN: 7.0, HAIKU: 7.0}, gpu="user PC, 32 GB GPU, via LM Link")).fix_data()
    assert fix
    assert "local, 32 GB GPU" in [a["sub"] for a in fix["arms"]]
    assert "needs a 32 GB GPU" in fix["models_note"]
    plain = Page(fix_rows({QWEN: 7.0, HAIKU: 7.0}, gpu="user PC")).fix_data()
    assert plain
    assert "local" in [a["sub"] for a in plain["arms"]]
    assert "GB" not in plain["models_note"]


def rules_rows(failed: int = 2, share_ok: bool = True) -> list[Any]:
    bar = "every case passes"
    out = [
        row("rule-cases", "r-1", "rules", "cases_total", 12, "rule-9", pass_bar=bar),
        row("rule-cases", "r-1", "rules", "cases_passed", 12 - failed, "rule-9", passed=not failed),
        row("rule-cases", "r-1", "rules", "cases_total", 4, "rule-4", pass_bar=bar),
        row("rule-cases", "r-1", "rules", "cases_passed", 4, "rule-4", passed=True),
    ]
    fair = "all three shares within 40-60 %"
    planted = "90 % interval of the spawn A side's share outside 40-60 %"
    for case, pass_bar, laid_out in (("fair-map", fair, share_ok), ("planted-map", planted, True)):
        for metric, ok in (("share_spawn_a", True), ("share_as_laid_out", laid_out)):
            out.append(
                row("bot-sanity", "b-1", "bots", metric, 50, case, pass_bar=pass_bar, passed=ok)
            )
    return out


def test_rule_note_is_built_from_the_log_and_the_band_from_the_bot_rows() -> None:
    data = Page(rules_rows()).rules_data()
    assert data
    note = data["note"]
    assert "2 of 16 rule cases fail, in rule 9 (passages wide enough)" in note
    assert "pocket" not in note and "known row" not in note
    assert "green 40–60 % band" in note and "its 90 % interval outside the band" in note
    assert data["band"] == [40, 60]
    clean = Page(rules_rows(failed=0)).rules_data()
    assert clean and "Every rule case passes." in clean["note"]


def test_a_bot_map_is_right_only_when_every_judged_row_passes() -> None:
    data = Page(rules_rows(share_ok=False)).rules_data()
    assert data
    fair = next(b for b in data["bots"] if b["name"] == "fair-map")
    assert fair["ok"] is False and data["bots_ok"] == 1 and data["bots_total"] == 2
    assert "Not every fair map lands" in data["note"]


def test_the_page_draws_the_band_from_data() -> None:
    assert "left:45%;width:10%" not in (EVALS_DIR / OUT_FILE).read_text(encoding="utf-8")
    data = build_data(read_results())
    assert data["rules"]["band"] == [45, 55]
    assert "45–55 % band" in data["rules"]["note"] and "95 % interval" in data["rules"]["note"]


def screening_rows(with_qwen: bool) -> list[Any]:
    out = [
        row("fix-agent", "fix-screening", "zai-org/glm-4.7-flash@low", "goal_met", 0, f"paper#{i}")
        for i in (1, 2, 3)
    ]
    return out + fix_rows({HAIKU: 7.0, QWEN: 7.0} if with_qwen else {HAIKU: 7.0})


def test_the_local_note_names_qwen_only_when_its_reference_row_passes() -> None:
    with_qwen = Page(screening_rows(True)).local_data()
    assert with_qwen
    assert "Qwen 4 35B A3B stays the smallest local model good enough." in with_qwen["note"]
    without = Page(screening_rows(False)).local_data()
    assert without
    assert "Qwen 4 35B A3B" not in without["note"]


def test_the_memory_note_claims_spread_only_for_requests_and_rounds() -> None:
    data = build_data(read_results())
    note = data["memory"]["note"]
    assert note.startswith("Requests and rounds:")
    assert "Goal met and refusals are plain counts, not tested" in note
    assert "requests and rounds inside run spread" in data["score"][-1][1]


NOTES_TEXT = """## rule-cases
- Rules <b>ok</b> and `code`.
More: [rules write-up](2026-12-05-rules-and-bots.md)

## bot-sanity
- Bots fine.
More: [rules write-up](2026-12-05-rules-and-bots.md)

## safety-data
- Data fine.

## safety-text
- Text fine.
"""


def means_of(tmp_path: Path) -> dict[str, Any]:
    (tmp_path / "notes.md").write_text(NOTES_TEXT, encoding="utf-8")
    return build_data([], read_notes(tmp_path / "notes.md"))["means"]


def test_means_merge_rules_and_safety_notes_with_labels_and_links(tmp_path: Path) -> None:
    means = means_of(tmp_path)
    assert set(means) == {"rules", "safety"}
    assert [n["label"] for n in means["rules"]] == ["Rule cases", "Bot sanity"]
    assert [n["label"] for n in means["safety"]] == ["Photo data", "Written text"]
    assert means["rules"][0]["more"] == [
        {
            "text": "rules write-up",
            "href": "https://github.com/DannyKuk/map-prototyper/blob/main/docs/evals/2026-12-05-rules-and-bots.md",
        }
    ]
    assert means["safety"][0]["more"] == []


def test_every_page_box_gets_its_notes_from_the_committed_file() -> None:
    means = build_data([], read_notes(EVALS_DIR / "notes.md"))["means"]
    assert set(means) == {"fix", "edge", "local", "sketch", "rules", "safety", "memory"}
    assert all(len(n["bullets"]) >= 3 for boxes in means.values() for n in boxes)


def test_note_text_is_escaped_by_the_page_and_cannot_close_the_script(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    log.write_text("", encoding="utf-8")
    (tmp_path / "notes.md").write_text(
        "## fix-memory\n- </script><script>alert(1)</script> `x`\n", encoding="utf-8"
    )
    html = build(log)
    assert "alert(1)" in html
    assert "<script>alert" not in html and "</script><script" not in html
    assert html.count("<script>") == 1
    template = (Path(__file__).parents[1] / "app/evals/eval_page.html").read_text(encoding="utf-8")
    assert "esc(t).replace(" in template and "<code>$1</code>" in template


def test_the_page_reads_notes_next_to_its_log_not_the_real_ones(tmp_path: Path) -> None:
    log = tmp_path / "results.jsonl"
    log.write_text("", encoding="utf-8")
    assert json.loads(_blob(build(log)))["means"] == {}
    (tmp_path / "notes.md").write_text("## fix-memory\n- Mine.\n", encoding="utf-8")
    assert json.loads(_blob(build(log)))["means"]["memory"][0]["bullets"] == ["Mine."]


def _blob(html: str) -> str:
    start = html.index("const D=") + len("const D=")
    return html[start : html.index(";\n", start)].replace("\\u003c", "<")
