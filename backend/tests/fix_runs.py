"""Whole fix runs through the graph: each round's best card approved, a round with none skipped."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.agent.runs import PipelineRunner, RunStatus
from app.agent.state import MAX_FIX_ROUNDS
from app.fixes.outcome import goal_misses
from app.fixes.propose import round_tag
from app.fixes.rank import gap
from app.fixes.suggestion import TRY
from app.memory.service import FixMemory
from app.settings import Settings
from tests.bot_games import PATH as BOT_GAMES_PATH
from tests.bot_games import bot_games

FIXTURES = Path(__file__).parent / "fixtures"
MAPS = {
    "paper": "paper-sketch.layout.json",
    "no-cover-a": "planted-no-cover-a.layout.json",
    "x-near-b": "planted-x-near-b.layout.json",
    "whiteboard": "whiteboard-sketch.layout.json",
}


def load_map(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / MAPS[name]).read_text())


@dataclass
class Step:
    """The map after a round (round 0: as drawn) and what the round showed and approved.

    After a skip the graph plays nothing again, so the numbers are the round before's."""

    round: int
    layout: dict[str, Any]
    failing: list[int]  # must rules
    shares: tuple[float, float, float]  # team A as laid out, swapped, spawn A pooled
    fair: bool
    cards: list[str] = field(default_factory=list)
    borderline: bool = False  # the playtest after the round could have said the opposite
    card_borderline: list[bool] = field(default_factory=list)  # per card of the round
    card_texts: list[tuple[list[int], list[int], str]] = field(default_factory=list)  # + breaks
    approved: str | None = None
    approved_cost: float | None = None  # the approved card's total change cost
    problem: str | None = None
    tried: list[tuple[str, str, str]] = field(default_factory=list)  # idea, code, reason
    requests: int = 0
    cost_usd: float = 0.0
    misses: int = 0  # failing must rules, plus the fairness (see `goal_misses`)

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
            f"approved: {self.approved or '-'} | {self.requests} requests ${self.cost_usd:.4f}"
        )


@dataclass
class FixRun:
    steps: list[Step]
    status: RunStatus
    note: str | None  # the scene's: null when the goal was met
    cost_usd: float  # the run's ledger
    lines: list[str] = field(default_factory=list)  # the plain-words lines the rounds sent
    cached_tokens: int = 0  # prompt tokens the provider read from its cache, over the run
    calls: int = 0  # every model call on the run's ledger, in a round or not


def _step(round_no: int, state: dict[str, Any]) -> Step:
    check, play = state["check"], state["playtest"]
    failing = [r["id"] for r in check["rules"] if r["kind"] == "must" and not r["passed"]]
    shares = (play["normal"]["a_win_rate"], play["swapped"]["a_win_rate"], play["spawn_a_win_rate"])
    step = Step(round_no, state["layout_versions"][-1]["layout"], failing, shares, play["fair"])
    assert step.gap == gap(play)
    step.borderline = play["borderline"]
    step.misses = goal_misses(len(failing), play)
    return step


async def _fix_run(layout, settings, may_start, say, memory, extra=False) -> FixRun:
    async with PipelineRunner.open(settings, memory=memory) as runner:
        run_id, graph_input = runner.create(layout=layout)
        run = await runner.run(run_id, graph_input)
        steps = [_step(0, await runner.state(run_id))]
        say(steps[0].line())
        while run.question:
            ask = run.question
            # the recorded runs keep the openings open; an extra round only when asked for
            if ask["kind"] in ("openings", "suggestions"):
                tries = ask["kind"] == "suggestions" and extra and may_start(ask["round"])
                choice = TRY if tries else ask["skip"]
                run = await runner.answer(run_id, ask["interrupt_id"], choice)
                continue
            n, best = ask["round"], (ask["options"] or [None])[0]
            go_on = n >= MAX_FIX_ROUNDS or may_start(n + 1)  # an extra round was let in when asked
            choice = "stop" if not go_on else best["id"] if best else "skip"
            run = await runner.answer(run_id, ask["interrupt_id"], choice)
            step = _step(n, await runner.state(run_id))
            calls = [c for c in runner.calls.calls(run_id) if c.tag == round_tag(n)]
            step.cards = [o["label"] for o in ask["options"]]
            step.card_borderline = [o["borderline"] for o in ask["options"]]
            step.card_texts = [(o["fixes"], o["breaks"], o["reason"]) for o in ask["options"]]
            step.approved = best["label"] if best and choice == best["id"] else None
            step.approved_cost = best["cost"] if step.approved else None
            step.problem = ask["problem"]
            step.tried = [(t["idea"], t["code"], t["reason"]) for t in ask.get("tried", [])]
            step.requests, step.cost_usd = len(calls), sum(c.cost_usd for c in calls)
            steps.append(step)
            say(step.line())
        state = await runner.state(run_id)
        note = (state.get("scene") or {}).get("note")
        sent = runner.history.after(run_id)
        lines = [e.data["line"] for e in sent if e.event == "progress" and e.data.get("line")]
        ledger = runner.calls.calls(run_id)
        cached = sum(c.cached_tokens for c in ledger)
        return FixRun(steps, run.status, note, run.cost_usd, lines, cached, len(ledger))


def fix_run(
    layout: dict[str, Any],
    settings: Settings,
    *,
    may_start: Callable[[int], bool] = lambda _: True,
    say: Callable[[str], None] = lambda _: None,
    memory: FixMemory | None = None,
    games: Path = BOT_GAMES_PATH,
    record_games: bool | None = None,
    extra: bool = False,
) -> FixRun:
    """The graph from the layout to the scene, with `FIX_ROUNDS=luna` in `settings` and the real
    stages. `may_start(n)` False before round n stops the run there instead. The bots' games are
    read from the recorded fixture (`games`), and played for real on a miss; `record_games` True
    saves those. `extra` answers Yes to the extra rounds for rule 8 (each still `may_start`)."""
    with bot_games(games, record_games):
        return asyncio.run(_fix_run(layout, settings, may_start, say, memory, extra))
