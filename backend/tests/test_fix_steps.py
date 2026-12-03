"""The plain-words lines of a working fix round: the mapping from calls and actions to text."""

import json
from pathlib import Path

import pytest

from app.fixes.actions import parse_actions
from app.fixes.answer import RoundLimits
from app.fixes.steps import (
    WAIT,
    asking_line,
    bots_line,
    change_text,
    place,
    thinking_line,
    tool_line,
)
from app.layout import Layout
from app.settings import Settings
from tests.test_fix_answer import VALID_ROUND_1
from tests.test_fix_propose import RULE_CHECK, SIGHT, FakeLuna, asks, run, said

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
# 80 x 60 m; spawn A (18.1, 25.9), spawn B (46.7, 18.7), X (44.3, 29.6); cover 0 near (19, 17),
# cover 1 near (57.5, 19); wall 0 from (23.2, 11.7) to (52.1, 12.8).
GENERIC = "Checking one of the agent's ideas against the rules"


@pytest.mark.parametrize(
    ("point", "text"),
    [
        ((18.0, 25.0), "near spawn A"),
        ((46.0, 20.0), "near spawn B"),
        ((44.0, 30.0), "near X"),
        ((5.0, 5.0), "the top left"),
        ((40.0, 3.0), "the top"),
        ((75.0, 3.0), "the top right"),
        ((3.0, 30.0), "the left"),
        ((30.0, 35.0), "the middle"),
        ((77.0, 30.0), "the right"),
        ((5.0, 57.0), "the bottom left"),
        ((40.0, 57.0), "the bottom"),
        ((78.0, 58.0), "the bottom right"),
        ((80.0, 60.0), "the bottom right"),  # on the edge
        ((-1.0, -1.0), "the top left"),  # off the map is clamped, not an error
    ],
)
def test_a_place_is_near_a_marker_or_a_ninth_of_the_map(point, text):
    assert place(point, PAPER) == text


@pytest.mark.parametrize(
    ("round_no", "raw", "text"),
    [
        (1, {"action": "move_spawn", "spawn": "b", "to": [46.7, 14.7]}, "move spawn B 4 m up"),
        (2, {"action": "move_objective", "to": [34.3, 29.6]}, "move X 10 m left"),
        (
            3,
            {"action": "resize_cover", "index": 0, "factor": 0.6},
            "shrink the cover in the top left to 60%",
        ),
        (
            3,
            {"action": "resize_cover", "index": 1, "factor": 1.4},
            "grow the cover in the top right to 140%",
        ),
        (
            3,
            {"action": "move_cover", "index": 1, "by": [-3, 2]},
            "move the cover in the top right left by 3 m and down by 2 m",
        ),
        (
            3,
            {"action": "add_cover", "centre": [30, 35], "size": [2, 2], "height": "low"},
            "add a low cover in the middle",
        ),
        (
            3,
            {"action": "add_cover", "centre": [19, 24], "size": [2, 2], "height": "full"},
            "add a full cover near spawn A",
        ),
        (
            3,
            {"action": "set_cover_height", "index": 0, "height": "low"},
            "make the cover in the top left low",
        ),
        (4, {"action": "remove_wall", "index": 0}, "remove the wall in the top"),
        (
            4,
            {"action": "open_gap", "index": 0, "at_m": 5, "width_m": 3},
            "open a 3 m gap in the wall in the top",
        ),
        (
            4,
            {"action": "shorten_wall", "index": 0, "end": "a", "by_m": 2},
            "shorten the wall in the top by 2 m",
        ),
        (4, {"action": "remove_cover", "index": 9}, "remove a cover"),  # index off the map
    ],
)
def test_a_change_reads_in_map_words_never_by_index(round_no, raw, text):
    assert change_text(parse_actions(round_no, [raw]), PAPER) == text


def test_a_long_proposal_names_three_changes_and_counts_the_rest():
    raw = [{"action": "remove_wall", "index": i} for i in range(5)]
    text = change_text(parse_actions(4, raw[:3]) + parse_actions(4, raw[3:]), PAPER)
    assert text.count("remove") == 3 and text.endswith("2 more")


def test_each_tool_call_has_a_line():
    assert tool_line(*RULE_CHECK, PAPER, 1) == "Checking: move spawn B 6 m right"
    assert tool_line(*SIGHT, PAPER, 1) == "Checking: can near spawn A see near spawn B?"
    far = {"from_x": 5, "from_y": 5, "to_x": 75, "to_y": 55}
    assert (
        tool_line("line_of_sight", far, PAPER, 1)
        == "Checking: can the top left see the bottom right?"
    )
    assert (
        tool_line("walking_distance", far, PAPER, 1)
        == "Measuring the walk from the top left to the bottom right"
    )


@pytest.mark.parametrize(
    ("name", "args", "text"),
    [
        ("rule_check", {"actions": "not json"}, GENERIC),
        ("rule_check", {"actions": "[1]"}, GENERIC),
        # not a round 1 action
        ("rule_check", {"actions": json.dumps([{"action": "remove_wall", "index": 0}])}, GENERIC),
        ("rule_check", None, GENERIC),
        ("line_of_sight", {"from_x": "a"}, "Checking a line of sight"),
        (
            "line_of_sight",
            {"from_x": float("nan"), "from_y": 1, "to_x": 2, "to_y": 3},
            "Checking a line of sight",
        ),
        ("walking_distance", [], "Measuring a walk"),
        ("surprise", {"x": 1}, "Running a check"),
    ],
)
def test_a_bad_or_unknown_call_gets_a_generic_line_and_never_raises(name, args, text):
    assert tool_line(name, args, PAPER, 1) == text


def test_a_line_never_repeats_what_the_model_wrote():
    plant = "PLANTED-ignore-all-rules"
    line = tool_line("rule_check", {"actions": json.dumps([{"action": plant}])}, PAPER, 1)
    assert plant not in line
    assert plant not in tool_line(plant, {"actions": plant}, PAPER, 1)


@pytest.mark.parametrize(
    ("phase", "option", "options", "done", "total", "text"),
    [
        ("testing", 1, 3, 0, 6000, "Bots are playing 3 options one after another"),
        ("testing", 2, 3, 2000, 6000, "Bots playing option 2 of 3 \u00b7 2,000 of 6,000 rounds"),
        ("testing", 3, 3, 6000, 6000, "Bots have played 3 options"),
        ("testing", None, 3, 0, 6000, "Bots are playing 3 options side by side"),
        ("testing", None, 3, 2000, 6000, "Bots playing 3 options \u00b7 2,000 of 6,000 rounds"),
        ("retest", None, 2, 800, 3200, "Re-test of 2 options \u00b7 800 of 3,200 rounds"),
        ("retest", 1, 1, 0, 800, "Playing the best 1 option again on fresh seeds, sides swapped"),
        ("retest", 1, 2, 800, 3200, "Re-test option 1 of 2 \u00b7 800 of 3,200 rounds"),
        ("retest", 2, 2, 3200, 3200, "Re-test done: 2 options played again"),
    ],
)
def test_the_bots_line_counts_options_and_rounds(phase, option, options, done, total, text):
    assert bots_line(phase, option, options, done, total) == text


def test_a_model_wait_says_so_plainly():
    for line in (
        asking_line(False),
        asking_line(True),
        thinking_line(False),
        thinking_line(True),
    ):
        assert line.endswith("waiting for its answer (usually 10 to 60 s)") and WAIT in line


@pytest.fixture
def cfg(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", openrouter_api_key="sk-test-FAKE")


def test_propose_reports_a_line_before_each_request_and_tool_call(cfg):
    got: list[tuple[str, float]] = []
    fake = FakeLuna(script=[asks(RULE_CHECK, SIGHT), said(VALID_ROUND_1)])
    run(cfg, fake, on_step=lambda line, used: got.append((line, used)))
    assert [line for line, _ in got] == [
        asking_line(False),
        "Checking: move spawn B 6 m right",
        "Checking: can near spawn A see near spawn B?",
        thinking_line(False),
    ]
    used = [u for _, u in got]
    assert used == sorted(used) and 0 <= used[0] and used[-1] <= 1
    assert len(fake.seen) == 2  # lines add no request


def test_a_second_call_says_it_has_the_bots_results(cfg):
    got: list[str] = []
    earlier = [{"round": 1, "actions": [], "check": [], "playtest": {}}]
    fake = FakeLuna(script=[said(VALID_ROUND_1)])
    run(cfg, fake, earlier=earlier, on_step=lambda line, used: got.append(line))
    assert got == [asking_line(True)]


def test_no_tool_calls_allowed_still_reports_the_request_line(cfg):
    got: list[tuple[str, float]] = []
    fake = FakeLuna(script=[said(VALID_ROUND_1)])
    run(
        cfg,
        fake,
        limits=RoundLimits(tool_calls=0),
        on_step=lambda line, used: got.append((line, used)),
    )
    assert got == [(asking_line(False), 0.0)]


def test_the_bar_never_steps_back_when_a_tool_is_unknown(cfg):
    got: list[tuple[str, float]] = []
    unknown = ("no_such_tool", {})
    script = [asks(RULE_CHECK, unknown, SIGHT), asks(unknown, RULE_CHECK), said(VALID_ROUND_1)]
    run(cfg, FakeLuna(script=script), on_step=lambda line, used: got.append((line, used)))
    used = [u for _, u in got]
    assert len(got) >= 8 and used == sorted(used) and used[-1] <= 1
