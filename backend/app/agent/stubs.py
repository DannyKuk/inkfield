"""Stub stage results read from the test fixtures: no model, no rules run, no bots."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.agent.fix_contract import RETRY, Phase, fix_progress
from app.fixes import suggestion
from app.fixes.actions import (
    EXTRA_ROUNDS,
    ActionRefused,
    apply_actions,
    parse_actions,
    removed_covers,
)
from app.fixes.outcome import outcome_of
from app.fixes.steps import asking_line, bots_line
from app.fixes.validate import check_spots
from app.layout import Layout

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")
BOT_ROUNDS = 1000  # per option; a phase's rounds are the options' together
FRAME = (80.0, 45.0)  # the map the fixture's coordinates are drawn on; others are scaled to fit
UNFAIR_ROUNDS = 4  # the sample playtest is unfair through the last round, then fair


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / "pipeline" / f"{name}.json").read_text())


def _round_fixture(round_no: int) -> dict[str, Any]:
    """A round's sample cards; an extra round (cover and walls) shows round 3's covers."""
    rounds = _fixture("fix-options")["rounds"]
    return rounds.get(str(round_no)) or {"options": rounds["3"]["options"]}


def sample_layout(name: str) -> dict[str, Any]:
    if name not in SAMPLES:
        raise ValueError(f"unknown sample {name!r}, expected one of {SAMPLES}")
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    return layout.model_dump(mode="json")


HOME = sample_layout("digital-sketch")["markers"]  # where the fixture's moves start from


def check_layout(layout: dict[str, Any]) -> dict[str, Any]:
    return _fixture("check")


def playtest(round_no: int) -> dict[str, Any]:
    """The sample playtest of that round: unfair, as in round 2, until the rounds are used up."""
    reports = _fixture("playtest")
    return reports[min(round_no, 2) - 1] if round_no <= UNFAIR_ROUNDS else reports[-1]


def _scaled(action: dict[str, Any], layout: dict[str, Any]) -> dict[str, Any]:
    """The action moved from the fixture's frame onto this map: a spawn or X moves by the same
    offset from where it stands now, other points are scaled."""
    fx, fy = layout["size_m"][0] / FRAME[0], layout["size_m"][1] / FRAME[1]

    def point(p: list[float]) -> list[float]:
        return [round(p[0] * fx, 1), round(p[1] * fy, 1)]

    scaled = dict(action)
    if (marker := _marker(action)) is not None:
        (x, y), (hx, hy), (tx, ty) = layout["markers"][marker], HOME[marker], action["to"]
        scaled["to"] = [round(x + (tx - hx) * fx, 1), round(y + (ty - hy) * fy, 1)]
    for key in ("a", "b"):
        if key in scaled:
            scaled[key] = point(scaled[key])
    if "points" in scaled:
        scaled["points"] = [point(p) for p in scaled["points"]]
    return scaled


def _marker(action: dict[str, Any]) -> str | None:
    match action["action"]:
        case "move_spawn":
            return f"spawn_{action['spawn']}"
        case "move_objective":
            return "objective"
    return None


def _checked(
    round_no: int, layout: dict[str, Any], actions: list[dict[str, Any]], asked: Layout
) -> dict[str, Any] | None:
    """The layout after the actions, or None where a real proposal's spot checks refuse them."""
    before = Layout.model_validate(layout)
    try:
        typed = parse_actions(round_no, actions)
        after = apply_actions(before, round_no, typed)
        check_spots(before, after, asked, removed_covers(typed))
    except ActionRefused:
        return None
    return after.model_dump(mode="json")


def fix_options(
    round_no: int, layout: dict[str, Any], asked: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """The round's sample options with `before` and `after` made from `layout`, less those the
    spot checks refuse. `asked`: the map the `outside` questions were asked on."""
    on = Layout.model_validate(layout if asked is None else asked)
    options = []
    for option in _round_fixture(round_no)["options"]:
        actions = [_scaled(a, layout) for a in option["actions"]]
        if (after := _checked(round_no, layout, actions, on)) is not None:
            options.append({**option, "actions": actions, "before": layout, "after": after})
    return options


SAMPLE_FAILED = "Sample: this stub round fails on purpose"
SAMPLE_NOTE = (
    "No model call failed. This stub round is made to fail once so the screen can be shown; "
    "Try again gives the cards."
)


def fix_round(
    round_no: int,
    layout: dict[str, Any],
    check: dict[str, Any],
    playtest: dict[str, Any],
    retries: int = 0,
    asked: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What `propose_fixes` leaves for `approve`; `retries` is the earlier tries of this round."""
    outcome = outcome_of(check, playtest, round_no - 1)
    escalation, details, failing = outcome.summary, outcome.message, outcome.failing_ids
    rule8 = next((r for r in check["rules"] if r["id"] == suggestion.AIM_RULE), None)
    if round_no in EXTRA_ROUNDS and rule8:
        (escalation, details), failing = suggestion.escalation(rule8), [suggestion.AIM_RULE]
    fixture = _round_fixture(round_no)
    problem = fixture.get("problem")
    if retries >= fixture.get("problem_tries", retries + 1):
        problem = None
    options = [] if problem else fix_options(round_no, layout, asked)
    if not options and problem is None:
        problem = "no_safe_change"
    return {
        "options": options,
        "problem": problem,
        **({"question": SAMPLE_FAILED, "sample": SAMPLE_NOTE} if problem == "failed" else {}),
        "escalation": escalation,
        "escalation_details": details,
        "failing": failing,
        **({k: fixture[k] for k in ("tried", "tried_more") if k in fixture} if problem else {}),
    }


def propose_round(
    run_id: str,
    round_no: int,
    layout: dict[str, Any],
    check: dict[str, Any],
    playtest: dict[str, Any],
    retries: int,
    on_event: Callable[[dict[str, Any]], None],
    settings: Any = None,
    pass_no: int = 0,
    asked: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], float]:
    """`fix_stage.propose_round` from the fixture: no model, no bots, nothing spent."""
    found = fix_round(round_no, layout, check, playtest, retries, asked)
    for event in fix_steps(round_no, len(found["options"])):
        on_event(event)
    return found, 0.0


def retries_of(approved: list[dict[str, Any]], round_no: int, pass_no: int = 0) -> int:
    """The retries of this round in this pass (answers from before the pass kept a pass of 0)."""
    return sum(
        1
        for a in approved
        if a["round"] == round_no and a["answer"] == RETRY and a.get("pass", 0) == pass_no
    )


def fix_steps(round_no: int, options: int) -> list[dict[str, Any]]:
    """One round's progress events: the ideas, then each option tested, then each tested again."""

    def phase(name: Phase, first: float, last: float) -> list[dict[str, Any]]:
        total = options * BOT_ROUNDS
        return [
            fix_progress(
                round_no,
                name,
                round(first + (last - first) * finished / options, 3),
                bots_line(name, min(finished + 1, options), options, finished * BOT_ROUNDS, total),
                option=min(finished + 1, options),
                options=options,
                bot_rounds_done=finished * BOT_ROUNDS,
                bot_rounds_total=total,
            )
            for finished in range(options + 1)
        ]

    if not options:  # nothing to test: the ideas are all there is
        return [
            fix_progress(round_no, "ideas", 0.0, asking_line(False)),
            fix_progress(round_no, "ideas", 1.0),
        ]
    return [
        fix_progress(round_no, "ideas", 0.0, asking_line(False)),
        *phase("testing", 0.2, 0.8),
        *phase("retest", 0.8, 1.0),
    ]
