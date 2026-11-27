"""Stub stage results read from the test fixtures: no model, no rules, no bots."""

import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.agent.fix_contract import RETRY, Phase, fix_progress
from app.fixes.outcome import round_outcome
from app.layout import Layout
from app.rules.base import RuleResult

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")
BOT_ROUNDS = 1000  # per option; a phase's rounds are the options' together
FRAME = (80.0, 45.0)  # the map the fixture's coordinates are drawn on; others are scaled to fit
UNFAIR_ROUNDS = 4  # the sample playtest is unfair through the last round, then fair


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / "pipeline" / f"{name}.json").read_text())


def sample_layout(name: str) -> dict[str, Any]:
    if name not in SAMPLES:
        raise ValueError(f"unknown sample {name!r}, expected one of {SAMPLES}")
    layout = Layout.model_validate_json((FIXTURES / f"{name}.layout.json").read_text())
    return layout.model_dump(mode="json")


def check_layout(layout: dict[str, Any]) -> dict[str, Any]:
    return _fixture("check")


def playtest(round_no: int) -> dict[str, Any]:
    """The sample playtest of that round: unfair, as in round 2, until the rounds are used up."""
    reports = _fixture("playtest")
    return reports[min(round_no, 2) - 1] if round_no <= UNFAIR_ROUNDS else reports[-1]


def _scaled(action: dict[str, Any], layout: dict[str, Any]) -> dict[str, Any]:
    """The action with its points moved from the fixture's frame onto this map."""
    fx, fy = layout["size_m"][0] / FRAME[0], layout["size_m"][1] / FRAME[1]

    def point(p: list[float]) -> list[float]:
        return [round(p[0] * fx, 1), round(p[1] * fy, 1)]

    scaled = dict(action)
    for key in ("to", "a", "b"):
        if key in scaled:
            scaled[key] = point(scaled[key])
    if "points" in scaled:
        scaled["points"] = [point(p) for p in scaled["points"]]
    return scaled


def _change(layout: dict[str, Any], action: dict[str, Any]) -> dict[str, Any]:
    """`layout` with one action done; only the actions the sample options use."""
    changed = {**layout, "markers": {**layout["markers"]}}
    match action["action"]:
        case "move_spawn":
            changed["markers"][f"spawn_{action['spawn']}"] = action["to"]
        case "move_objective":
            changed["markers"]["objective"] = action["to"]
        case "add_cover":
            cover = {"points": action["points"], "height": action["height"]}
            changed["covers"] = [*layout["covers"], cover]
        case other:
            raise ValueError(f"the stub does not do {other!r}")
    return changed


def fix_options(round_no: int, layout: dict[str, Any]) -> list[dict[str, Any]]:
    """The round's sample options with `before` and `after` made from `layout`."""
    options = []
    for option in _fixture("fix-options")["rounds"][str(round_no)]["options"]:
        after = layout
        actions = [_scaled(a, layout) for a in option["actions"]]
        for action in actions:
            after = _change(after, action)
        after = Layout.model_validate(after).model_dump(mode="json")
        options.append({**option, "actions": actions, "before": layout, "after": after})
    return options


def fix_round(
    round_no: int,
    layout: dict[str, Any],
    check: dict[str, Any],
    playtest: dict[str, Any],
    retries: int = 0,
) -> dict[str, Any]:
    """What `propose_fixes` leaves for `approve`; `retries` is the earlier tries of this round."""
    outcome = _outcome(check, playtest, round_no - 1)
    fixture = _fixture("fix-options")["rounds"][str(round_no)]
    problem = fixture.get("problem")
    if retries >= fixture.get("problem_tries", retries + 1):
        problem = None
    options = [] if problem else fix_options(round_no, layout)
    return {
        "options": options,
        "problem": problem,
        "escalation": outcome.message,
        "failing": outcome.failing_ids,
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
) -> tuple[dict[str, Any], float]:
    """`fix_stage.propose_round` from the fixture: no model, no bots, nothing spent."""
    found = fix_round(round_no, layout, check, playtest, retries)
    for event in fix_steps(round_no, len(found["options"])):
        on_event(event)
    return found, 0.0


def retries_of(approved: list[dict[str, Any]], round_no: int) -> int:
    return sum(1 for a in approved if a["round"] == round_no and a["answer"] == RETRY)


def _outcome(check: dict[str, Any], playtest: dict[str, Any], rounds_done: int):
    rules = [RuleResult(**r) for r in check["rules"]]
    rate = SimpleNamespace  # the outcome reads only the three win shares of a playtest
    shares = rate(
        normal=rate(a_win_rate=playtest["normal"]["a_win_rate"]),
        swapped=rate(a_win_rate=playtest["swapped"]["a_win_rate"]),
        spawn_a_win_rate=playtest["spawn_a_win_rate"],
    )
    return round_outcome(rules, shares, rounds_done)  # type: ignore[arg-type]


def fix_steps(round_no: int, options: int) -> list[dict[str, Any]]:
    """One round's progress events: the ideas, then each option tested, then each tested again."""

    def phase(name: Phase, first: float, last: float) -> list[dict[str, Any]]:
        total = options * BOT_ROUNDS
        return [
            fix_progress(
                round_no,
                name,
                round(first + (last - first) * finished / options, 3),
                option=min(finished + 1, options),
                options=options,
                bot_rounds_done=finished * BOT_ROUNDS,
                bot_rounds_total=total,
            )
            for finished in range(options + 1)
        ]

    if not options:  # nothing to test: the ideas are all there is
        return [fix_progress(round_no, "ideas", 0.0), fix_progress(round_no, "ideas", 1.0)]
    return [
        fix_progress(round_no, "ideas", 0.0),
        *phase("testing", 0.2, 0.8),
        *phase("retest", 0.8, 1.0),
    ]
