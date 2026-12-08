"""The fix-memory eval's reading of a run and the order it runs in: small fakes, no model."""

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.agent.runs import RunStatus
from app.evals.results import validate_result
from app.fixes.actions import parse_actions
from app.fixes.propose import _budget_reason
from app.llm.recording import RecordingLeak
from app.memory import lookup
from app.memory.fix_text import fix_line
from app.memory.problem import Roles
from app.memory.record import map_id
from app.memory.service import FixMemory
from tests import eval_fix_memory as ev
from tests.fix_runs import FixRun, Step
from tests.replay import replay_settings
from tests.test_eval_fix_memory import Inner, keep
from tests.test_fix_memory import COVERS, NO_COVER_A, chroma_cannot_embed, play, report_of  # noqa: F401

BEFORE = NO_COVER_A.model_dump(mode="json")
LOSING_A = {**play(0.2), "fair": False}  # spawn A wins 20%: it is the losing side
SHARES = (0.2, 0.8, 0.2)
FAIR = (0.5, 0.5, 0.5)


def record_of(fix_text: str) -> dict[str, Any]:
    return {
        "problem": {"text": "Round 3, 60 x 40 m: a problem.", "losing_side": "A"},
        "fix": {"text": fix_text},
        "outcome": {"shares": {"pooled": 0.3}, "band": "unfair", "failing_must": []},
    }


def note_of(found: Any = None, past: list[str] | None = None) -> ev.Note:
    return ev.Note(found, BEFORE, report_of(NO_COVER_A), LOSING_A, past or [])


def fix_text() -> str:
    return fix_line(NO_COVER_A, parse_actions(3, COVERS), report_of(NO_COVER_A), Roles("A"))


def fake_round(**kw: Any) -> Any:
    proposals = [SimpleNamespace(actions=parse_actions(3, COVERS))]
    call = SimpleNamespace(proposals=proposals, stopped=None)
    fields = {
        "calls": [call],
        "goal_met": False,
        "refusals": [],
        "options": [],
        "stopped": None,
    }
    return SimpleNamespace(**{**fields, **kw})


def test_a_shown_line_parses_back_to_the_kind_of_its_fix():
    text = fix_text()
    line = lookup.shown_line(record_of(text))  # the lookup's own line, not a copy of its shape
    assert ev.shown_kinds([line]) == {lookup.NUMBER.sub("#", text)}
    assert ev.shown_kinds(["not a past fix"]) == set()


def test_the_kind_of_a_proposal_has_its_numbers_masked():
    kind = ev.kind_of_actions(note_of(), 3, parse_actions(3, COVERS))
    assert kind.startswith("add # low covers") and not re.search(r"\d", kind.replace("#", ""))
    assert kind == lookup.NUMBER.sub("#", fix_text())


def test_a_broken_map_is_an_error_not_a_missing_kind():
    note = ev.Note(None, {"version": 1}, report_of(NO_COVER_A), LOSING_A, [])
    with pytest.raises(ValidationError):
        ev.kind_of_actions(note, 3, parse_actions(3, COVERS))


def test_round_facts_of_a_round_that_showed_a_matching_fix():
    options = [{"cost": 3.0, "actions": COVERS}]
    past = [lookup.shown_line(record_of(fix_text()))]
    facts = ev.round_facts(note_of(fake_round(options=options), past), 3, {"label": "x"})
    assert facts["proposer_calls"] == 1 and facts["call1_found_card"] is False
    assert (facts["shown"], facts["call1_kind_shown"], facts["approved_kind_shown"]) == (
        1,
        True,
        True,
    )
    assert facts["change_cost"] == 3.0 and facts["cards"] == 1 and facts["refusals"] == 0


def test_round_facts_with_nothing_shown_and_a_goal_met_by_call_1():
    found = fake_round(goal_met=True, refusals=["a", "b"], stopped="the model call failed (X)")
    facts = ev.round_facts(note_of(found), 3, None)
    assert facts["call1_found_card"] is True and facts["refusals"] == 2
    assert facts["call1_kind_shown"] is None and facts["stopped"].startswith("the model call")
    assert "change_cost" not in facts
    two = fake_round(
        goal_met=True, calls=[SimpleNamespace(proposals=[]), SimpleNamespace(proposals=[])]
    )
    assert ev.round_facts(note_of(two), 3, None)["call1_found_card"] is False
    assert ev.round_facts(note_of(None), 3, None) == {}  # the round never finished


def step(n: int, shares: tuple, failing: list[int] | None = None, **kw: Any) -> Step:
    fair = all(0.45 <= s <= 0.55 for s in shares)
    return Step(n, BEFORE, failing or [], shares, fair, **kw)


@pytest.mark.parametrize(
    ("shares", "failing", "misses"),
    [(FAIR, [], 0), (FAIR, [3, 9], 2), ((0.4, 0.6, 0.4), [], 1), ((0.2, 0.8, 0.2), [3], 3)],
)
def test_misses_count_failing_rules_and_a_far_play_twice(shares, failing, misses):
    assert ev.misses_of(step(1, shares, failing)) == misses


def tally_with(rounds: dict[int, ev.Note], label: str = "m/on/1") -> ev.Tally:
    tally = ev.Tally(cap=0.25)
    for n, note in rounds.items():
        tally.notes[label, n] = note
    tally.live[label, 1], tally.seconds[label, 1] = 0.004, 12.34
    return tally


def run_of(*steps: Step) -> FixRun:
    return FixRun(list(steps), RunStatus.DONE, None, 0.01)


def test_a_run_is_summarised_with_rounds_to_the_goal_and_what_was_paid():
    steps = [
        step(0, SHARES),
        step(1, SHARES, problem="no_safe_change", requests=6, cost_usd=0.01),
        step(2, FAIR, approved="Add 2 low covers", requests=7, cost_usd=0.007),
    ]
    tally = tally_with({1: note_of(fake_round()), 2: note_of(fake_round())})
    out = ev.summarise("m", "on", 1, run_of(*steps), tally, "m/on/1")
    assert out["valid"] and out["rounds_to_goal"] == 2 and out["goal_met"]
    assert (out["requests"], out["spend_usd"], out["live_usd"]) == (13, 0.017, 0.004)
    assert out["luna_seconds"] == 12.3 and out["misses_end"] == 0 and out["gap_end"] == 0.0
    assert out["start"]["gap"] == 30.0 and out["start"]["fair"] is False
    assert [r["round"] for r in out["rounds"]] == [1, 2]


def test_a_run_that_never_meets_the_goal_counts_five_rounds():
    steps = [step(0, SHARES), step(1, SHARES, problem="no_safe_change", requests=6)]
    out = ev.summarise(
        "m", "off", 2, run_of(*steps), tally_with({1: note_of(fake_round())}), "m/on/1"
    )
    assert out["rounds_to_goal"] == ev.NEVER and not out["goal_met"] and out["misses_end"] == 2


def summed(found: Any, step1: Step) -> dict[str, Any]:
    done = run_of(step(0, SHARES), step1)
    return ev.summarise("m", "on", 1, done, tally_with({1: note_of(found)}), "m/on/1")


@pytest.mark.parametrize(
    "stopped",
    [
        "the model call failed (APIError)",  # call 2 failed after call 1 gave cards
        "the model could not be set up (ProviderRefused)",
        "a kind of stop not known yet",
    ],
)
def test_an_error_stop_makes_the_run_not_comparable(stopped):
    out = summed(fake_round(stopped=stopped), step(1, FAIR, approved="x", requests=3))
    assert out["valid"] is False and out["failed_rounds"] == [1]


def test_a_budget_stop_is_an_ordinary_outcome():
    reason = _budget_reason(0.0212, 0.02)  # the product's own words for it
    out = summed(fake_round(stopped=reason), step(1, FAIR, approved="x", requests=9))
    assert out["valid"] is True and out["failed_rounds"] == []
    assert out["budget_stopped_rounds"] == [1]


def test_a_round_with_no_readable_proposal_is_an_ordinary_outcome():
    out = summed(fake_round(calls=[], options=[]), step(1, SHARES, problem="failed", requests=2))
    assert out["valid"] is True and out["failed_rounds"] == []


def test_the_table_names_each_run_the_means_and_what_was_paid():
    steps = [step(0, SHARES), step(1, FAIR, approved="x", requests=4, cost_usd=0.01)]
    good = ev.summarise(
        "no-cover-b", "off", 1, run_of(*steps), tally_with({1: note_of(fake_round())}, "a"), "a"
    )
    bad = {**good, "arm": "on", "valid": False, "failed_rounds": [1]}
    cut = ev.incomplete("x-near-a", "off", 1, "no recording", None)
    result = {
        "cap_usd": 0.25,
        "paid_total_usd": 0.1234,
        "paid_this_invocation_usd": 0.05,
        "runs": [good, bad, cut],
    }
    table = ev.markdown(result)
    assert "$0.1234 in all invocations ($0.0500 in this one)" in table
    assert "| no-cover-b | off | 1 | 1 |" in table and "not comparable: round [1] failed" in table
    assert "| x-near-a | off | 1 | stopped: no recording |" in table
    assert "| no-cover-b | off | 1 of 1 | 4 | $0.0100 | 1 | 0 |" in table
    assert "| no-cover-b | on | 0 of 1 |" in table


def test_the_log_gets_a_row_per_measure_and_run_and_a_stopped_row_for_a_run_cut_short():
    good = ev.summarise(
        "no-cover-b", "off", 1, run_of(step(0, SHARES), step(1, FAIR, requests=4, cost_usd=0.01)),
        tally_with({1: note_of(fake_round())}, "a"), "a",
    )  # fmt: skip
    replayed = {**good, "arm": "on", "live_usd": 0.0}
    paid = {**good, "live_usd": 0.0123}
    cut = ev.incomplete("x-near-a", "off", 1, "no recording", None)
    rows = ev.log_rows({"runs": [paid, replayed, cut]}, "fix-memory-x", "abc12345")
    assert [(r["metric"], r["mode"]) for r in rows] == [
        ("rounds_to_goal", "live"), ("requests", "live"), ("refusals", "live"),
        ("rounds_to_goal", "replay"), ("requests", "replay"), ("refusals", "replay"),
        ("stopped", "replay"),
    ]  # fmt: skip
    assert rows[0]["cost_usd"] == 0.0123 and rows[3]["cost_usd"] is None
    assert rows[0]["arm"] == "openai/gpt-6-luna, memory off" and rows[0]["case"] == "no_cover_on_b"
    assert rows[0]["run_id"] == "fix-memory-x-no_cover_on_b-off-1" and rows[-1]["passed"] is False
    assert rows[0]["passed"] is True and rows[0]["value"] == 1
    for row in rows:
        validate_result(row)


def stopped_row(run: dict[str, Any]) -> dict[str, Any]:
    rows = ev.log_rows({"runs": [run]}, "fix-memory-x", "abc12345")
    assert [r["metric"] for r in rows] == ["stopped"]
    validate_result(rows[0])
    return rows[0]


def test_a_live_run_cut_short_by_the_cap_logs_live_with_what_it_was_billed():
    tally = ev.Tally(cap=0.25)
    tally.label = "x-near-a/on/2"
    tally.sent[tally.label], tally.live[tally.label, 2] = 3, 0.0123
    cut = ev.incomplete("x-near-a", "on", 2, "no recording", None, tally)
    row = stopped_row(cut)
    assert (row["mode"], row["cost_usd"]) == ("live", 0.0123)
    never_sent = ev.incomplete("x-near-a", "on", 3, "cap", None, tally)
    row = stopped_row(never_sent)
    assert (row["mode"], row["cost_usd"]) == ("replay", None)


def test_a_run_with_an_error_stopped_round_logs_its_bill_on_the_stopped_row():
    tally = tally_with({1: note_of(fake_round(stopped="the model call failed (X)"))}, "a")
    tally.sent["a"] = 2
    bad = ev.summarise("no-cover-b", "on", 1, run_of(step(0, SHARES), step(1, FAIR)), tally, "a")
    assert bad["valid"] is False
    row = stopped_row(bad)
    assert (row["mode"], row["cost_usd"]) == ("live", 0.004)


def test_a_request_sent_and_not_billed_still_makes_the_run_live():
    tally = ev.Tally(cap=0.25)
    tally.sent["no-cover-b/on/1"] = 1
    row = stopped_row(ev.incomplete("no-cover-b", "on", 1, "no recording", None, tally))
    assert (row["mode"], row["cost_usd"]) == ("live", 0.0)


# -- the order of the runs ---------------------------------------------------------------------


@pytest.fixture
def plan(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(ev, "seed", lambda *a: {"records": [], "starts": {}})
    monkeypatch.setattr(
        ev, "settings_for", lambda live, folder: replay_settings(recordings_dir=folder)
    )

    def one_run(name, arm, repeat, layout, memory, settings, transport, tally, say):
        calls.append(
            {
                "run": (name, arm, repeat),
                "folder": settings.recordings_dir.name,
                "layout": layout,
                "memory": memory,
                "spent": tally.spent,
            }
        )
        return {"map": name, "arm": arm, "repeat": repeat, "valid": True}

    monkeypatch.setattr(ev, "one_run", one_run)
    return calls


def run_all(tmp_path: Path, **kw: Any) -> dict[str, Any]:
    args = {"live": False, "cap": 0.25, "repeats": 3, "embedder": None, "say": lambda _: None}
    return ev.run_eval(tmp_path / "store", tmp_path / "rec", **{**args, **kw})


def test_each_repeat_has_its_own_folder_and_the_off_arm_goes_first(tmp_path, plan):
    run_all(tmp_path)
    expected = [
        ((name, arm, repeat), f"rep{repeat}")
        for repeat in (1, 2, 3)
        for name in ev.VARIANTS
        for arm in ("off", "on")
    ]
    assert [(c["run"], c["folder"]) for c in plan] == expected
    assert len(plan) == 12


def test_the_on_arm_reads_a_frozen_store_and_leaves_out_the_variants_own_map(tmp_path, plan):
    run_all(tmp_path, repeats=1)
    for call in plan:
        name, arm, _ = call["run"]
        assert call["layout"] == ev.variant_map(name)
        memory = call["memory"]
        if arm == "off":
            assert not memory.enabled and not isinstance(memory, ev.Frozen)
        else:
            assert isinstance(memory, ev.Frozen) and memory.enabled
            assert memory.exclude_map_ids == {map_id(ev.variant_map(name))}
            assert memory.begin(run_id="r") is None  # nothing is written
            assert map_id(ev.variant_map(name)) not in {map_id(ev.load_map(n)) for n in ev.SEEDS}


def test_earlier_invocations_spend_counts_and_is_reported(tmp_path, plan):
    keep(tmp_path / "rec" / "rep1", {"model": "m", "messages": []}, cost=0.2)
    result = run_all(tmp_path, live=True, repeats=1)
    assert plan[0]["spent"] == pytest.approx(0.2)
    assert result["paid_total_usd"] == pytest.approx(0.2)
    assert result["paid_this_invocation_usd"] == 0.0


def test_a_run_stopped_by_the_cap_ends_the_eval(tmp_path, monkeypatch, plan):
    real = ev.one_run

    def capped(*args):
        out = real(*args)
        if len(plan) == 3:
            args[7].capped = True
        return out

    monkeypatch.setattr(ev, "one_run", capped)
    result = run_all(tmp_path)
    assert len(plan) == 3 and "cap" in result["stopped"]


def test_a_run_does_not_start_when_the_cap_leaves_no_room_for_a_round(tmp_path, monkeypatch):
    def never(*args, **kw):
        raise AssertionError("the run started")

    monkeypatch.setattr(ev, "fix_run", never)
    tally = ev.Tally(cap=0.25, prior=0.24)
    transport = ev.EvalTransport(ev.Cassette(tmp_path), tally, True, 0.0063, inner=Inner())
    out = ev.one_run(
        "x-near-a",
        "off",
        1,
        ev.variant_map("x-near-a"),
        FixMemory(None),
        replay_settings(),
        transport,
        tally,
        lambda _: None,
    )
    assert out["stopped"] == "cap" and out["valid"] is False and tally.capped


def test_a_save_that_fails_inside_a_run_ends_it_with_the_totals(tmp_path, monkeypatch):
    def breaks(layout, settings, **kw):
        tally.broken = "the paid answer abc could not be saved (RecordingLeak)"
        raise RecordingLeak("a secret is in the answer")

    monkeypatch.setattr(ev, "fix_run", breaks)
    tally = ev.Tally(cap=0.25)
    transport = ev.EvalTransport(ev.Cassette(tmp_path), tally, True, 0.0063, inner=Inner())
    out = ev.one_run(
        "x-near-a",
        "off",
        1,
        ev.variant_map("x-near-a"),
        FixMemory(None),
        replay_settings(),
        transport,
        tally,
        lambda _: None,
    )
    assert out["valid"] is False and "could not be saved" in out["stopped"]
    assert tally.stopped


def test_a_crash_still_leaves_the_results_with_what_was_paid(tmp_path, monkeypatch, plan):
    def crashes(name, arm, repeat, layout, memory, settings, transport, tally, say):
        tally.book(1.0, 0.03)
        raise RecordingLeak("a secret is in the answer")

    monkeypatch.setattr(ev, "one_run", crashes)
    out = tmp_path / "out"
    with pytest.raises(RecordingLeak):
        run_all(tmp_path, out=out)
    saved = json.loads((out / "results.json").read_text())
    assert saved["paid_total_usd"] == pytest.approx(0.03)
    assert saved["stopped"] == "crashed: RecordingLeak"
    assert "Luna paid: $0.0300" in (out / "results.md").read_text()


def test_the_unsaved_costs_ledger_is_counted_by_the_next_invocation(tmp_path, plan):
    (tmp_path / "rec").mkdir()
    (tmp_path / "rec" / ev.UNSAVED).write_text('{"key": "k", "cost": 0.004, "why": "x"}\n')
    result = run_all(tmp_path, live=True, repeats=1)
    assert plan[0]["spent"] == pytest.approx(0.004)
    assert result["paid_total_usd"] == pytest.approx(0.004)
