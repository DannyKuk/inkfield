"""Whole fix runs on a map: each round's best card approved, applied, checked and played again."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.agent.check_stage import check_layout
from app.agent.fix_stage import applied
from app.agent.playtest_stage import playtest_layout
from app.agent.state import MAX_FIX_ROUNDS
from app.fixes.propose import LlmFor
from app.fixes.rank import gap
from app.fixes.round import run_fix_round
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
MAPS = {
    "paper": "paper-sketch.layout.json",
    "no-cover-a": "planted-no-cover-a.layout.json",
    "x-near-b": "planted-x-near-b.layout.json",
}


def load_map(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / MAPS[name]).read_text())


@dataclass
class Step:
    """The map after a round (round 0: as drawn) and what the round showed and approved."""

    round: int
    layout: dict[str, Any]
    failing: list[int]  # must rules
    shares: tuple[float, float, float]  # team A as laid out, swapped, spawn A pooled
    fair: bool
    cards: list[str] = field(default_factory=list)
    unshown: list[str] = field(default_factory=list)  # a lone improving card, not shown
    approved: str | None = None
    problem: str | None = None
    requests: int = 0
    cost_usd: float = 0.0

    @property
    def gap(self) -> float:
        return max(abs(s - 0.5) * 100 for s in self.shares)

    @property
    def goal_met(self) -> bool:
        return self.fair and not self.failing

    def line(self) -> str:
        normal, swapped, pooled = (round(s * 100, 1) for s in self.shares)
        shown = "; ".join(self.cards) or self.problem or "-"
        return (
            f"round {self.round}: failing must {self.failing or 'none'} | A {normal}% / "
            f"swapped {swapped}% / pooled {pooled}% (gap {self.gap:.1f}) | cards: {shown} | "
            f"unshown: {'; '.join(self.unshown) or '-'} | approved: {self.approved or '-'} | "
            f"{self.requests} requests ${self.cost_usd:.4f}"
        )


def _measured(round_no: int, layout: dict[str, Any]) -> tuple[dict, dict, Step]:
    """Check and playtest as the graph runs them before round `round_no` (its seeds)."""
    check = check_layout(layout)
    play = asyncio.run(playtest_layout(layout, round_no, lambda _: None))
    failing = [r["id"] for r in check["rules"] if r["kind"] == "must" and not r["passed"]]
    shares = (play["normal"]["a_win_rate"], play["swapped"]["a_win_rate"], play["spawn_a_win_rate"])
    step = Step(round_no - 1, layout, failing, shares, play["fair"])
    assert step.gap == gap(play)
    return check, play, step


def fix_run(
    layout: dict[str, Any],
    run_id: str,
    settings: Settings,
    *,
    llm_for: LlmFor | None = None,
    last_round: int = MAX_FIX_ROUNDS,
    may_start: Callable[[int], bool] = lambda _: True,
    say: Callable[[str], None] = lambda _: None,
) -> list[Step]:
    """Rounds until the goal is met or `last_round` ends; the best card is approved each round,
    a lone improving card (not shown, as the question needs 2) too. `may_start` can stop it."""
    check, play, step = _measured(1, layout)
    steps = [step]
    say(step.line())
    for round_no in range(1, last_round + 1):
        if steps[-1].goal_met or not may_start(round_no):
            break
        found = run_fix_round(
            run_id, round_no, layout, check, play, settings=settings, llm_for=llm_for
        )
        best = (found.options or found.unshown or [None])[0]
        if best:
            layout = applied(layout, round_no, best)
        check, play, step = _measured(round_no + 1, layout)
        step.cards = [o["label"] for o in found.options]
        step.unshown = [o["label"] for o in found.unshown]
        step.approved = best["label"] if best else None
        step.problem = found.problem
        step.requests = sum(c.model_calls for c in found.calls)
        step.cost_usd = found.cost_usd
        steps.append(step)
        say(step.line())
    return steps
