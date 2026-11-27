"""Stub stage results read from the test fixtures: no model, no rules, no bots."""

import json
from pathlib import Path
from typing import Any

from app.agent.fix_contract import Phase, fix_progress
from app.layout import Layout

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")
BOT_ROUNDS = 1000  # per option, as the sample numbers pretend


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
    """The sample playtest of that round; rounds past the last sample repeat the last one."""
    reports = _fixture("playtest")
    return reports[min(round_no, len(reports)) - 1]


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
        case "add_wall":
            changed["walls"] = [*layout["walls"], {"a": action["a"], "b": action["b"]}]
        case other:
            raise ValueError(f"the stub does not do {other!r}")
    return changed


def fix_options(round_no: int, layout: dict[str, Any]) -> list[dict[str, Any]]:
    """The round's sample options with `before` and `after` made from `layout` (maps of 40 m+)."""
    options = []
    for option in _fixture("fix-options")["rounds"][str(round_no)]:
        after = layout
        for action in option["actions"]:
            after = _change(after, action)
        after = Layout.model_validate(after).model_dump(mode="json")
        options.append({**option, "before": layout, "after": after})
    return options


def fix_round(round_no: int, layout: dict[str, Any]) -> dict[str, Any]:
    """What `propose_fixes` leaves for `approve`: options, no problem, the escalation message."""
    escalation = _fixture("fix-options")["escalation"].get(str(round_no))
    return {"options": fix_options(round_no, layout), "problem": None, "escalation": escalation}


def fix_steps(round_no: int, options: int) -> list[dict[str, Any]]:
    """One round's progress events: the ideas, then each option tested, then each tested again."""

    def phase(name: Phase, first: float, last: float) -> list[dict[str, Any]]:
        steps = []
        for i in range(1, options + 1):
            for done in (0, BOT_ROUNDS):
                progress = round(first + (last - first) * (i - 1 + done / BOT_ROUNDS) / options, 3)
                where = {"option": i, "options": options, "bot_rounds_done": done}
                steps.append(
                    fix_progress(round_no, name, progress, **where, bot_rounds_total=BOT_ROUNDS)
                )
        return steps

    return [
        fix_progress(round_no, "ideas", 0.0),
        *phase("testing", 0.2, 0.8),
        *phase("retest", 0.8, 1.0),
    ]
