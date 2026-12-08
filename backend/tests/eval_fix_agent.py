"""The fix agent comparison: every arm's fix rounds on the eval maps, repeated, one log.

    cd backend && uv run python -m tests.eval_fix_agent [--arms A ...] [--maps NAME ...]
        [--repeats N] [--run-id ID] [--model-host NAME] [--no-log] [--live --cap USD]

Replay is the default: recorded answers only, $0. A missing recording is a logged skip, never a
call. `--live` (with MODEL_MODE=record and a spend cap) sends the requests that have no
recording and saves their answers.
"""

import argparse
import datetime
import json
import os
import sqlite3
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.agent import scene_stage
from app.agent.runs import RUNS_DB, RunStatus
from app.evals.fix_stats import (
    SEED,
    Gap,
    SharedCost,
    bootstrap_gap,
    mean_cost,
    pooled_gap,
    shared_cost,
)
from app.evals.results import PROVIDERS, append_result, default_run_id
from app.fixes import propose, rank, tools
from app.fixes.actions import ActionRefused
from app.fixes.answer import NO_PROPOSAL_LIST, NOT_AN_OBJECT, _as_dict
from app.fixes.propose import ROUND_BUDGET_USD
from app.llm.cost import Call, CallStore
from app.llm.recording import Cassette, ReplayMiss, requests_sent
from app.llm.usage import usage_report
from app.prompts import load_prompt
from app.settings import Settings
from tests.eval_rule_cases import commit, machine
from tests.fix_runs import FIXTURES, FixRun, fix_run
from tests.record_fix_runs import _no_blender
from tests.replay import replay_settings

EVAL = "fix-agent"
COMMAND = "cd backend && uv run python -m tests.eval_fix_agent"
REPO = Path(__file__).resolve().parents[2]
PHOTOS = REPO / "docs" / "evals" / "photos"
REPORTS = REPO / "docs" / "evals"
EVAL_DIR = FIXTURES / "fix_agent_eval"  # outside fixtures/recorded: the tests never index it
RECORDINGS = EVAL_DIR / "recorded"  # one folder per repeat: repeats must not replay each other
GAMES = EVAL_DIR / "bot_games.json"
REPEATS = 3
GOAL_BAR = "A 45-55 % on all three shares and every must rule passes"
POOLED_BAR = "90 % interval of the goal-met gap to random, over all runs on all maps, above 0"
COST_BAR = "mean change cost no worse than random, over the maps both met the goal on"
GUARD_BAR = "no round, no request and no change on a map that meets the goal as drawn"
COMPARED_ROLES = ("normal", "hard")  # the maps the goal-met gap and the cost bar read
FIX_PROMPTS = ("fix_round", "tool_rule_check", "tool_line_of_sight", "tool_walking_distance")
SHORT = {
    "luna": ("openrouter", "openai/gpt-6-luna"),
    "haiku": ("anthropic", "claude-haiku-5-5"),
}


@dataclass(frozen=True)
class MapCase:
    number: int  # fixed and kept when a case is skipped: it seeds the random arm
    name: str
    kind: str  # "sample", "planted", "hand-drawn" or "edge"
    path: Path
    role: str = (
        "normal"  # "guard": fair as drawn; "hard": no fix known; "too-small": needs a bigger map
    )

    @property
    def photo(self) -> Path | None:
        """A hand-drawn map's photo, the drawing the user made from the sheet."""
        return next(iter(sorted(PHOTOS.glob(f"{self.name}-*.png"))), None)


def _case(number: int, name: str, kind: str, file: str, role: str = "normal") -> MapCase:
    return MapCase(number, name, kind, FIXTURES / file, role)


CASES = (
    _case(1, "paper", "sample", "paper-sketch.layout.json"),
    _case(2, "no-cover-a", "planted", "planted-no-cover-a.layout.json"),
    _case(3, "x-near-b", "planted", "planted-x-near-b.layout.json"),
    _case(4, "digital", "sample", "digital-sketch.layout.json"),
    _case(5, "whiteboard", "sample", "whiteboard-sketch.layout.json"),
    _case(6, "06-no-cover-a", "hand-drawn", "eval_maps/06-no-cover-a.layout.json"),
    _case(7, "07-x-near-b", "hand-drawn", "eval_maps/07-x-near-b.layout.json"),
    _case(8, "08-spawn-a-open", "hand-drawn", "eval_maps/08-spawn-a-open.layout.json"),
)

EDGE_DIR = "eval_edge"
EDGE_CASES = (
    _case(9, "fair-01-lanes", "edge", "eval_maps/01-lanes.layout.json", "guard"),
    _case(10, "fair-02-diagonals", "edge", "eval_maps/02-diagonals.layout.json", "guard"),
    _case(11, "fair-05-courtyard", "edge", "eval_maps/05-courtyard.layout.json", "guard"),
    _case(
        12,
        "hard-spawns-close",
        "edge",
        f"{EDGE_DIR}/hard-spawns-close.layout.json",
        "hard",
    ),
    _case(
        13,
        "too-small-box",
        "edge",
        f"{EDGE_DIR}/too-small-box.layout.json",
        "too-small",
    ),
    _case(
        14,
        "two-no-cover-a-spawn-a-open",
        "edge",
        f"{EDGE_DIR}/two-no-cover-a-spawn-a-open.layout.json",
    ),
    _case(
        15,
        "two-no-cover-a-sealed-room",
        "edge",
        f"{EDGE_DIR}/two-no-cover-a-sealed-room.layout.json",
    ),
    _case(
        16,
        "two-spawn-a-open-sealed-room",
        "edge",
        f"{EDGE_DIR}/two-spawn-a-open-sealed-room.layout.json",
    ),
    _case(17, "walls-sealed-room", "edge", f"{EDGE_DIR}/walls-sealed-room.layout.json"),
    _case(18, "walls-narrow-doors", "edge", f"{EDGE_DIR}/walls-narrow-doors.layout.json"),
)


def pooled_cases(cases: Sequence[MapCase]) -> list[MapCase]:
    """The maps the pooled gap and the cost bar read: the guard and too-small maps stay out."""
    return [c for c in cases if c.role in COMPARED_ROLES]


EFFORTS = ("low", "high", "none")  # LM Studio's reasoning effort, sent in each request


@dataclass(frozen=True)
class Arm:
    provider: str | None  # None: the random proposer
    model: str | None
    effort: str | None = None  # a local model's reasoning effort; part of the arm's name
    host: str | None = None  # where a local model runs: the log's machine, not the harness's
    round_usd: float | None = None  # a non-default round budget; part of the arm's name

    @property
    def label(self) -> str:
        if self.model is None:
            return "random"
        name = f"{self.model}@{self.effort}" if self.effort else self.model
        return f"{name}, round ${self.round_usd:g}" if self.round_usd is not None else name

    @property
    def random(self) -> bool:
        return self.provider is None


RANDOM = Arm(None, None)
RUN_BUDGET_USD: float = Settings.model_fields["run_budget_usd"].default


def parse_arm(text: str) -> Arm:
    """`random`, `luna`, `haiku`, or `<provider>:<model>[@low|@high|@none]` (e.g.
    `lmstudio:gpt-oss-20b@low`; the effort is for lmstudio only)."""
    if text == "random":
        return RANDOM
    if text in SHORT:
        return Arm(*SHORT[text])
    provider, _, model = text.partition(":")
    if provider == "claude-cli":
        raise ValueError("claude-cli cannot call the check tools: not an arm")
    model, _, effort = model.partition("@")
    if provider not in PROVIDERS or not model:
        raise ValueError(f"arm {text!r}: use random, luna, haiku or <provider>:<model>")
    if effort and (provider != "lmstudio" or effort not in EFFORTS):
        raise ValueError(f"arm {text!r}: only lmstudio takes @{'|@'.join(EFFORTS)}")
    return Arm(provider, model, effort or None)


def proposer_seed(case: MapCase, repeat: int) -> int:
    """The random arm's base seed; the rounds and calls add 100 and 10 each."""
    return 10_000 * case.number + 1_000 * repeat


def prompt_versions(arm: Arm) -> dict[str, str] | None:
    return None if arm.random else {n: load_prompt(n).version for n in FIX_PROMPTS}


@dataclass
class Run:
    case: MapCase
    arm: Arm
    repeat: int
    goal_met: bool
    change_cost: float  # the approved cards' total change cost
    rounds: int
    requests: int
    spend: float
    cached: int
    seconds: float
    sent: int = 0  # requests that left the machine (any answer)
    paid: float = 0.0  # the ledger's whole spend of a run that sent one, replayed requests included
    sent_cost: float = 0.0  # the cost of the requests this process sent, replayed ones left out
    faults: Faults | None = None  # a local model's request statistics
    approved: int = 0  # rounds whose card was approved
    misses: int = 0  # what still fails after the last round: failing must rules, plus the fairness
    fair: bool = False  # the shares after the last round are within the fair band
    calls: int = 0  # every model call on the run's ledger; `requests` counts the rounds' only

    @property
    def live(self) -> bool:
        return self.sent > 0


@dataclass
class Skip:
    case: MapCase
    arm: Arm
    repeat: int
    why: str
    failed: bool = False  # a run that broke, not one that could not start
    sent: int = 0  # as for a Run: a run that broke may still have sent requests
    paid: float = 0.0
    sent_cost: float = 0.0


Outcome = Run | Skip


@dataclass
class Faults:
    """What a local model's requests did: faults counted as the proposer meets them, timings and
    tokens read from the run's ledger."""

    tool_turns: int = 0  # replies that called a tool
    answers: int = 0  # replies that called none: the final answer of a call, or an ask again
    malformed_tool_calls: int = 0  # a tool call the reply could not carry out (bad JSON, no tool)
    tool_errors: int = 0  # a tool answered `error:` (unreadable actions, a point inside a wall)
    tool_refusals: int = 0  # rule_check answered `refused:`: all of them, input shape or limit
    tool_input_refusals: int = 0  # of those, an action the schema rejects ("A" for a spawn)
    unreadable_answers: int = 0  # the final answer is no JSON object with a list of proposals
    dropped_proposals: int = 0  # proposals dropped from a readable answer, or refused by the bots
    declined_answers: int = 0  # a readable answer with no proposal at all: the model gave no fix
    request_errors: int = 0  # requests that raised
    seconds: list[float] = field(default_factory=list)  # per request
    largest_prompt: int = 0
    largest_request: int = 0  # prompt plus answer tokens of one request

    @property
    def tool_limit_refusals(self) -> int:
        return self.tool_refusals - self.tool_input_refusals

    @property
    def asked_again(self) -> int:
        """Requests beyond one per reply or error: a plain reply asked again with the schema."""
        return max(len(self.seconds) - self.tool_turns - self.answers - self.request_errors, 0)

    @property
    def all_failed(self) -> bool:
        return bool(self.seconds) and self.request_errors == len(self.seconds)

    @property
    def seconds_mean(self) -> float:
        return sum(self.seconds) / len(self.seconds) if self.seconds else 0.0

    @property
    def seconds_max(self) -> float:
        return max(self.seconds, default=0.0)


class _Counting:
    """Wraps a bound model: counts the tool calls a reply failed to carry."""

    def __init__(self, bound: Any, faults: Faults) -> None:
        self.bound, self.faults = bound, faults

    def invoke(self, messages: Any) -> Any:
        reply = self.bound.invoke(messages)
        self.faults.malformed_tool_calls += len(getattr(reply, "invalid_tool_calls", None) or [])
        if getattr(reply, "tool_calls", None):
            self.faults.tool_turns += 1
        else:
            self.faults.answers += 1
        return reply


_RANGE_ERRORS = ("less_than", "less_than_equal", "greater_than", "greater_than_equal")


def is_input_shape(err: ActionRefused, raw: Any) -> bool:
    """True when the action list is the wrong shape; False when a value is outside a limit."""
    cause = err.__cause__
    if not isinstance(cause, ValidationError):  # no action key, unknown or wrong-round kind
        return not (isinstance(raw, list) and str(err).startswith("a proposal is 1 to"))
    first = cause.errors()[0]
    kind = first["type"]
    if kind in _RANGE_ERRORS:
        return False
    if kind in ("too_long", "too_short"):  # a list's size is a limit; a point's size is a shape
        return first.get("ctx", {}).get("field_type") == "Tuple"
    if kind == "value_error":  # the validators: how a shape is given, or its size
        return first["msg"].removeprefix("Value error, ").startswith("give ")
    return True


@contextmanager
def counting_faults(faults: Faults) -> Iterator[None]:
    """Counts, inside the proposer, the faults the ledger does not hold."""
    real = (propose.bind_tools, propose._run_tool, propose.check_answer)
    real_parse, real_test = tools.parse_actions, rank.BotRound.test

    def bind(llm: Any, tool_list: Any, **kw: Any) -> _Counting:
        return _Counting(real[0](llm, tool_list, **kw), faults)

    def tool(tool_map: Any, call: Any) -> Any:
        out = real[1](tool_map, call)
        text = str(out.content)
        faults.tool_errors += text.startswith("error:")
        faults.tool_refusals += text.startswith("refused:")
        return out

    def parse(round_no: int, raw: Any) -> Any:
        try:
            return real_parse(round_no, raw)
        except ActionRefused as err:
            faults.tool_input_refusals += is_input_shape(err, raw)
            raise

    def check(round_no: int, layout: Any, answer: Any) -> Any:
        out = real[2](round_no, layout, answer)
        unreadable = out.notes in ([NOT_AN_OBJECT], [NO_PROPOSAL_LIST])
        faults.unreadable_answers += unreadable
        faults.dropped_proposals += len(out.dropped)
        faults.declined_answers += not unreadable and not _as_dict(answer).get("proposals")
        return out

    def test(self: Any, proposals: Any, on_progress: Any = None, exact: bool = False) -> Any:
        why = real_test(self, proposals, on_progress, exact)
        if not exact:  # exact: code's own fillers, not the model's proposals
            faults.dropped_proposals += sum(1 for w in why if w)  # refused when played
        return why

    propose.bind_tools, propose._run_tool, propose.check_answer = bind, tool, check  # type: ignore[assignment]
    tools.parse_actions, rank.BotRound.test = parse, test  # type: ignore[assignment]
    try:
        yield
    finally:
        propose.bind_tools, propose._run_tool, propose.check_answer = real  # type: ignore[assignment]
        tools.parse_actions, rank.BotRound.test = real_parse, real_test


def read_ledger(settings: Settings, faults: Faults) -> None:
    """Adds the run's requests (seconds, tokens, errors) from its ledger to `faults`."""
    with closing(sqlite3.connect(settings.runs_dir / RUNS_DB)) as db:
        rows = db.execute(
            "SELECT seconds, prompt_tokens, completion_tokens, error FROM calls ORDER BY id"
        ).fetchall()
    for seconds, prompt, completion, error in rows:
        faults.seconds.append(seconds)
        faults.largest_prompt = max(faults.largest_prompt, prompt)
        faults.largest_request = max(faults.largest_request, prompt + completion)
        faults.request_errors += error is not None


@contextmanager
def no_blender() -> Iterator[None]:
    real = scene_stage.build_in_blender_async
    scene_stage.build_in_blender_async = _no_blender
    try:
        yield
    finally:
        scene_stage.build_in_blender_async = real


@contextmanager
def noting_misses(misses: list[str]) -> Iterator[None]:
    """Keeps the key of every request that has no recording: a provider's client may wrap the
    error, and a round may turn it into a failed call, so the run itself cannot be trusted."""
    real = Cassette.replay

    def replay(self: Cassette, body: Any) -> dict[str, Any]:
        try:
            return real(self, body)
        except ReplayMiss as error:
            misses.append(error.key)
            raise

    Cassette.replay = replay  # type: ignore[method-assign]
    try:
        yield
    finally:
        Cassette.replay = real  # type: ignore[method-assign]


@contextmanager
def noting_sent_cost(total: list[float]) -> Iterator[None]:
    """Adds to `total` the cost of each ledger call whose request left the machine; a call
    answered from a recording adds nothing. The calls of a run do not overlap."""
    real = CallStore.add
    seen = [requests_sent()]

    def add(self: CallStore, run_id: str, call: Call) -> None:
        real(self, run_id, call)
        if requests_sent() > seen[0]:
            total[0] += call.cost_usd
        seen[0] = requests_sent()

    CallStore.add = add  # type: ignore[method-assign]
    try:
        yield
    finally:
        CallStore.add = real  # type: ignore[method-assign]


def settings_for(arm: Arm, case: MapCase, repeat: int, recordings: Path, live: bool) -> Settings:
    update: dict[str, Any] = {
        "fix_rounds": "random" if arm.random else "luna",
        "fix_random_seed": proposer_seed(case, repeat),
        "fix_memory": "off",  # every arm gets the same prompt, with no past fixes
        "scene_dressing": "off",
        "langsmith_tracing": False,
        "recordings_dir": recordings,
        "data_dir": Path(tempfile.mkdtemp(prefix="fix-agent-")),
    }
    if arm.provider:
        update |= {"llm_provider": arm.provider, "model": arm.model}
    if (
        arm.round_usd is not None
    ):  # the run's own cap scales with the round's, or it would end the round early
        update |= {
            "fix_round_usd": arm.round_usd,
            "run_budget_usd": RUN_BUDGET_USD * arm.round_usd / ROUND_BUDGET_USD,
        }
    if arm.effort:
        update["lmstudio_reasoning_effort"] = arm.effort
    if live:
        return Settings(model_mode="record_missing", **update)
    return replay_settings(**update)


def ledger_spend(settings: Settings) -> float:
    return usage_report(settings.runs_dir / RUNS_DB).totals.cost_usd


def one_run(
    case: MapCase,
    arm: Arm,
    repeat: int,
    *,
    recordings: Path,
    games: Path,
    live: bool,
    record_games: bool | None,
) -> Outcome:
    layout = json.loads(case.path.read_text())
    settings = settings_for(arm, case, repeat, recordings, live)
    misses: list[str] = []
    faults, sent_cost = Faults(), [0.0]
    before, started = requests_sent(), time.monotonic()

    def spend() -> dict[str, Any]:  # read after the run, so a run that broke still counts
        sent = requests_sent() - before
        return {
            "sent": sent,
            "paid": ledger_spend(settings) if sent else 0.0,
            "sent_cost": sent_cost[0],
        }

    try:
        with (
            no_blender(),
            noting_misses(misses),
            counting_faults(faults),
            noting_sent_cost(sent_cost),
        ):
            done = fix_run(layout, settings, games=games, record_games=record_games)
    except Exception as error:
        if misses:
            return Skip(case, arm, repeat, "not recorded", **spend())
        why = f"run failed ({type(error).__name__})"
        return Skip(case, arm, repeat, why, failed=True, **spend())
    seconds = time.monotonic() - started
    if misses:  # the graph ended the run on the miss, with no question left
        return Skip(case, arm, repeat, "not recorded", **spend())
    if done.status != RunStatus.DONE:
        return Skip(case, arm, repeat, f"run ended {done.status}", failed=True, **spend())
    run = run_of(case, arm, repeat, done, seconds, **spend())
    if arm.provider == "lmstudio":
        read_ledger(settings, faults)
        if faults.all_failed:  # a model that is not there is no failed goal
            return Skip(case, arm, repeat, "every request failed", failed=True, **spend())
        run.faults = faults
    return run


def run_of(
    case: MapCase,
    arm: Arm,
    repeat: int,
    done: FixRun,
    seconds: float,
    *,
    sent: int = 0,
    paid: float = 0.0,
    sent_cost: float = 0.0,
) -> Run:
    rounds = done.steps[1:]
    return Run(
        case,
        arm,
        repeat,
        goal_met=done.steps[-1].goal_met,
        misses=done.steps[-1].misses,
        fair=done.steps[-1].fair,
        approved=sum(s.approved is not None for s in rounds),
        change_cost=round(sum(s.approved_cost or 0.0 for s in rounds), 2),
        rounds=len(rounds),
        requests=sum(s.requests for s in rounds),
        calls=done.calls,
        spend=done.cost_usd,
        cached=done.cached_tokens,
        seconds=round(seconds, 1),
        sent=sent,
        paid=paid,
        sent_cost=sent_cost,
    )


def recordings_in(root: Path) -> Callable[[int], Path]:
    return lambda repeat: root / f"rep{repeat}"


def run_all(
    cases: Sequence[MapCase],
    arms: Sequence[Arm],
    repeats: int,
    *,
    recordings: Callable[[int], Path],
    games: Path,
    live: bool = False,
    cap: float = 0.0,
    record_games: bool | None = None,
    say: Callable[[str], None] = print,
) -> list[Outcome]:
    out: list[Outcome] = []
    paid = 0.0  # every run that sent a request, at its whole spend, however it ended
    for case in cases:
        has_photo = case.kind != "hand-drawn" or case.photo is not None
        for arm in arms:
            for repeat in range(1, repeats + 1):
                if not has_photo:
                    result: Outcome = Skip(case, arm, repeat, "no photo of the hand-drawn map")
                elif live and paid >= cap:
                    result = Skip(case, arm, repeat, f"spend cap ${cap:.2f} reached")
                else:
                    result = one_run(
                        case,
                        arm,
                        repeat,
                        recordings=recordings(repeat),
                        games=games,
                        live=live,
                        record_games=record_games,
                    )
                    paid += result.paid
                out.append(result)
                say(describe(result))
    return out


def describe(o: Outcome) -> str:
    head = f"{o.case.name} | {o.arm.label} | repeat {o.repeat}"
    if isinstance(o, Skip):
        return f"{head}: skipped, {o.why}"
    met = "goal met" if o.goal_met else "goal not met"
    line = (
        f"{head}: {met}, {o.rounds} rounds, {o.requests} requests, cost {o.change_cost}, "
        f"${o.spend:.4f}, {o.cached} cached tokens, {o.seconds}s"
    )
    if f := o.faults:
        line += (
            f"; per request {f.seconds_mean:.1f}s mean, {f.seconds_max:.1f}s max, largest "
            f"{f.largest_request} tokens; {f.tool_turns} tool turns, {f.answers} answers; "
            f"malformed tool calls {f.malformed_tool_calls}, tool errors {f.tool_errors}, tool "
            f"refusals {f.tool_input_refusals} of input and {f.tool_limit_refusals} of limit, "
            f"unreadable answers {f.unreadable_answers}, dropped proposals "
            f"{f.dropped_proposals}, declined answers {f.declined_answers}, "
            f"request errors {f.request_errors}"
        )
    return line


# --- the log -----------------------------------------------------------------------------


def base_row(
    run_id: str, sha: str, arm: Arm, case: str, flags: str, live: bool = False
) -> dict[str, Any]:
    return {
        "date": datetime.date.today().isoformat(),
        "commit": sha,
        "eval": EVAL,
        "run_id": run_id,
        "arm": arm.label,
        "provider": arm.provider,
        "machine": arm.host or machine(),
        "case": case,
        "prompt_versions": prompt_versions(arm),
        "command": COMMAND + flags,
        "mode": "live" if live else "replay",
    }


def goal_metric(case: MapCase) -> str:
    """A run's goal row: guard and too-small maps log theirs apart, so a goal-met count over the
    log reads only the compared maps."""
    return "goal_met" if case.role in COMPARED_ROLES else "goal_met_uncompared"


def run_rows(o: Outcome, run_id: str, sha: str, flags: str) -> list[dict[str, Any]]:
    """A run's rows, case `<map>#<repeat>`; its spend, cached tokens and seconds sit on the
    goal row only, so a sum over the columns counts each once."""
    base = base_row(run_id, sha, o.arm, f"{o.case.name}#{o.repeat}", flags, o.sent > 0)
    if isinstance(o, Skip):
        why = f" ({o.why})"
        metric = "run_failed" if o.failed else "run_skipped"
        row = {
            **base,
            "metric": metric,
            "value": 1,
            "unit": "bool",
            "command": base["command"] + why,
        }
        return [row | {"cost_usd": round(o.sent_cost, 6)} if o.sent_cost else row]
    goal = goal_metric(o.case)
    rows = [
        (goal, int(o.goal_met), "bool"),
        ("change_cost", o.change_cost, "cost"),
        ("rounds", o.rounds, "rounds"),
        ("requests", o.requests, "requests"),
        ("spend_usd", round(o.spend, 6), "usd"),
        ("cached_tokens", o.cached, "tokens"),
        ("seconds", o.seconds, "s"),
    ]
    if o.case.kind == "edge":
        rows += [
            ("final_misses", o.misses, "misses"),
            ("final_fair", int(o.fair), "bool"),
            ("cards_approved", o.approved, "cards"),
        ]
    if f := o.faults:
        rows += [
            ("tool_turns", f.tool_turns, "replies"),
            ("answers", f.answers, "replies"),
            ("asked_again", f.asked_again, "requests"),
            ("malformed_tool_calls", f.malformed_tool_calls, "calls"),
            ("tool_errors", f.tool_errors, "calls"),
            ("tool_input_refusals", f.tool_input_refusals, "calls"),
            ("tool_limit_refusals", f.tool_limit_refusals, "calls"),
            ("unreadable_answers", f.unreadable_answers, "answers"),
            ("dropped_proposals", f.dropped_proposals, "proposals"),
            ("declined_answers", f.declined_answers, "answers"),
            ("request_errors", f.request_errors, "requests"),
            ("largest_prompt_tokens", f.largest_prompt, "tokens"),
            ("largest_request_tokens", f.largest_request, "tokens"),
        ]
        if o.live:  # a replay's seconds are not the model's
            rows += [
                ("seconds_per_request_mean", round(f.seconds_mean, 1), "s"),
                ("seconds_per_request_max", round(f.seconds_max, 1), "s"),
            ]
    out = []
    for metric, value, unit in rows:
        row = {**base, "metric": metric, "value": value, "unit": unit}
        if metric == goal:
            row |= {
                "pass_bar": GOAL_BAR,
                "passed": o.goal_met,
                "cost_usd": round(o.sent_cost if o.sent else o.spend, 6),
                "cached_tokens": o.cached,
                "seconds": o.seconds,
            }
        out.append(row)
    return out


@dataclass
class Cell:
    """One arm on one map: its goal-met flags and the change costs of the runs that met it."""

    met: list[bool]
    costs: list[float]


def cells(outcomes: Sequence[Outcome]) -> dict[tuple[str, str], Cell]:
    out: dict[tuple[str, str], Cell] = {}
    for o in outcomes:
        if isinstance(o, Run):
            cell = out.setdefault((o.case.name, o.arm.label), Cell([], []))
            cell.met.append(o.goal_met)
            if o.goal_met:
                cell.costs.append(o.change_cost)
    return out


def pooled_arm_gap(
    table: dict[tuple[str, str], Cell], cases: Sequence[MapCase], arm: Arm
) -> Gap | None:
    """The arm's goal-met gap to random over all runs on the maps both ran."""
    mine = {c.name: table[(c.name, arm.label)].met for c in cases if (c.name, arm.label) in table}
    base = {c.name: table[(c.name, "random")].met for c in cases if (c.name, "random") in table}
    return pooled_gap(mine, base)


def shared_arm_cost(
    table: dict[tuple[str, str], Cell], cases: Sequence[MapCase], arm: Arm
) -> SharedCost | None:
    """The arm's mean change cost against random's, on the maps where both met the goal."""
    mine = {c.name: table[(c.name, arm.label)].costs for c in cases if (c.name, arm.label) in table}
    base = {c.name: table[(c.name, "random")].costs for c in cases if (c.name, "random") in table}
    return shared_cost(mine, base)


def summary_rows(
    outcomes: Sequence[Outcome],
    cases: Sequence[MapCase],
    arms: Sequence[Arm],
    run_id: str,
    sha: str,
    flags: str,
) -> list[dict[str, Any]]:
    """Per arm and map: goal-met rate, the gap to random with its interval, the mean change cost;
    per arm over all maps: the pooled gap, the maps better than random, and the cost on the shared
    maps against random's."""
    table = cells(outcomes)
    pooled = pooled_cases(cases)
    rows: list[dict[str, Any]] = []

    def add(
        arm: Arm,
        case: str,
        metric: str,
        value: float,
        unit: str,
        vs_random: bool = False,
        **more: Any,
    ) -> None:
        labels = {arm.label, "random"} if vs_random else {arm.label}
        live = any(
            o.sent > 0 and o.arm.label in labels and case in ("all maps", o.case.name)
            for o in outcomes
        )
        rows.append(
            {
                **base_row(run_id, sha, arm, case, flags, live),
                "metric": metric,
                "value": value,
                "unit": unit,
                **more,
            }
        )

    def vs_add(*args: Any, **more: Any) -> None:
        add(*args, vs_random=True, **more)

    for arm in arms:
        better = compared = 0
        for case in cases:
            cell, rnd = table.get((case.name, arm.label)), table.get((case.name, "random"))
            if cell is None:
                continue
            add(arm, case.name, "goal_met_rate", round(sum(cell.met) / len(cell.met), 4), "ratio")
            if (cost := mean_cost(cell.costs)) is not None:
                add(arm, case.name, "mean_change_cost", round(cost, 3), "cost")
            if arm.random or rnd is None or case.role not in COMPARED_ROLES:
                continue
            gap = bootstrap_gap(cell.met, rnd.met, seed=SEED + case.number)
            assert gap is not None  # both have runs
            compared += 1
            better += gap.better
            vs_add(arm, case.name, "goal_met_gap", round(gap.gap, 4), "ratio")
            for end, v in (("low", gap.low), ("high", gap.high)):
                vs_add(arm, case.name, f"goal_met_gap_ci90_{end}", round(v, 4), "ratio")
        if compared:
            vs_add(arm, "all maps", "maps_better_than_random", better, f"of {compared} maps")
            total = pooled_arm_gap(table, pooled, arm)
            assert total is not None  # a compared map has runs on both sides
            vs_add(
                arm,
                "all maps",
                "goal_met_gap_pooled",
                round(total.gap, 4),
                "ratio",
                pass_bar=POOLED_BAR,
                passed=total.better,
            )
            for end, v in (("low", total.low), ("high", total.high)):
                vs_add(arm, "all maps", f"goal_met_gap_pooled_ci90_{end}", round(v, 4), "ratio")
            if (shared := shared_arm_cost(table, pooled, arm)) is not None:
                vs_add(
                    arm,
                    "all maps",
                    "mean_change_cost_shared",
                    round(shared.arm, 3),
                    "cost",
                    pass_bar=COST_BAR,
                    passed=shared.passed,
                )
                vs_add(
                    arm, "all maps", "mean_change_cost_shared_random", round(shared.base, 3), "cost"
                )
        for case in cases:
            if case.kind == "edge":
                for metric, value, unit, bar in edge_detail(outcomes, case, arm):
                    add(arm, case.name, metric, value, unit, **bar)
    return rows


def edge_runs(outcomes: Sequence[Outcome], case: MapCase, arm: Arm) -> tuple[list[Run], bool]:
    """The arm's runs on the map, and whether any of its runs broke (a failed skip)."""
    mine = [o for o in outcomes if o.case.name == case.name and o.arm.label == arm.label]
    return [o for o in mine if isinstance(o, Run)], any(
        isinstance(o, Skip) and o.failed for o in mine
    )


def guard_held(runs: Sequence[Run], broke: bool) -> bool:
    return not broke and all(
        r.goal_met and r.rounds == 0 and r.calls == 0 and r.change_cost == 0 for r in runs
    )


def edge_detail(
    outcomes: Sequence[Outcome], case: MapCase, arm: Arm
) -> list[tuple[str, float, str, dict[str, Any]]]:
    """An edge map's rows for one arm: (metric, value, unit, bar); no mean with no run to read."""
    runs, broke = edge_runs(outcomes, case, arm)
    if not runs and not broke:
        return []

    def mean(xs: list[float]) -> float:
        return round(sum(xs) / len(xs), 3)

    out: list[tuple[str, float, str, dict[str, Any]]] = []
    if case.role == "guard":
        held = guard_held(runs, broke)
        out.append(("guard_held", int(held), "bool", {"pass_bar": GUARD_BAR, "passed": held}))
    missed = [r for r in runs if not r.goal_met]
    if case.role == "hard" and (missed or broke):
        out.append(("missed_clean", int(not broke), "bool", {}))
        if missed:
            out.append(("mean_final_misses", mean([r.misses for r in missed]), "misses", {}))
    if case.role == "too-small" and runs:
        out.append(("runs_left_fair", sum(r.fair for r in runs), "runs", {}))
        out.append(("mean_final_misses", mean([r.misses for r in runs]), "misses", {}))
    if case.role in COMPARED_ROLES and runs:
        out.append(("mean_cards_approved", mean([r.approved for r in runs]), "cards", {}))
    return out


def edge_lines(
    outcomes: Sequence[Outcome], cases: Sequence[MapCase], arms: Sequence[Arm]
) -> list[str]:
    """What each guard, hard and too-small map says per arm; empty with none of them in the run."""
    lines = [
        "| Edge map | Arm | Result |",
        "|---|---|---|",
    ]
    for case in cases:
        if case.role == "normal":
            continue
        for arm in arms:
            runs, broke = edge_runs(outcomes, case, arm)
            if not runs and not broke:
                continue
            lines.append(f"| {case.name} | {arm.label} | {edge_text(case, runs, broke)} |")
    return lines if len(lines) > 2 else []


def edge_text(case: MapCase, runs: Sequence[Run], broke: bool) -> str:
    if case.role == "guard":
        if guard_held(runs, broke):
            return "held: no round, no request, no change"
        return (
            "BROKEN: "
            + ("a run broke; " if broke else "")
            + f"rounds {[r.rounds for r in runs]}, calls {[r.calls for r in runs]}, "
            f"cost {[r.change_cost for r in runs]}"
        )
    if not runs:
        return "a run broke; no runs"
    n = len(runs)
    note = "; a run broke" if broke else ""
    if case.role == "too-small":
        fair = sum(r.fair for r in runs)
        rounds = sum(r.rounds for r in runs) / n
        spend = sum(r.spend for r in runs) / n
        return (
            f"goal met {sum(r.goal_met for r in runs)}/{n}, left fair {fair}/{n}, "
            f"rounds {rounds:.1f}, spend ${spend:.4f} (means){note}"
        )
    missed = [r for r in runs if not r.goal_met]
    if not missed:
        return f"goal met in {n}/{n} runs{note}"
    ended = "not a clean stop (a run broke)" if broke else "clean stop"
    misses = sum(r.misses for r in missed) / len(missed)
    return f"goal missed in {len(missed)}/{n} runs: {ended}, final misses {misses:.1f} (mean)"


def log(rows: Sequence[dict[str, Any]], path: Path | None = None) -> None:
    for row in rows:
        append_result(row, path)


def table_lines(
    outcomes: Sequence[Outcome], cases: Sequence[MapCase], arms: Sequence[Arm]
) -> list[str]:
    table = cells(outcomes)
    skipped = {(o.case.name, o.arm.label) for o in outcomes if isinstance(o, Skip)}
    lines = [
        "| Map | Arm | Goal met | Gap to random (90 % interval) | Mean change cost |",
        "|---|---|---|---|---|",
    ]
    for case in cases:
        for arm in arms:
            cell, rnd = table.get((case.name, arm.label)), table.get((case.name, "random"))
            if cell is None:
                why = "skipped" if (case.name, arm.label) in skipped else "-"
                lines.append(f"| {case.name} | {arm.label} | {why} | | |")
                continue
            gap = (
                bootstrap_gap(cell.met, rnd.met, seed=SEED + case.number)
                if rnd is not None and not arm.random and case.role in COMPARED_ROLES
                else None
            )
            shown = "-" if gap is None else f"{gap.gap:+.2f} ({gap.low:+.2f} to {gap.high:+.2f})"
            cost = mean_cost(cell.costs)
            lines.append(
                f"| {case.name} | {arm.label} | {sum(cell.met)}/{len(cell.met)} | {shown} | "
                f"{'-' if cost is None else f'{cost:.1f}'} |"
            )
    return lines


def verdict_lines(
    outcomes: Sequence[Outcome], cases: Sequence[MapCase], arms: Sequence[Arm]
) -> list[str]:
    table = cells(outcomes)
    pooled = pooled_cases(cases)
    lines: list[str] = []
    for arm in arms:
        if arm.random:
            continue
        gap = pooled_arm_gap(table, pooled, arm)
        if gap is None:
            lines.append(f"- {arm.label}: no map with runs on both sides.")
            continue
        verdict = "beats" if gap.better else "does not beat"
        line = (
            f"- {arm.label}: pooled goal-met gap to random {gap.gap:+.2f} "
            f"({gap.low:+.2f} to {gap.high:+.2f}), {verdict} random"
        )
        if (shared := shared_arm_cost(table, pooled, arm)) is None:
            lines.append(f"{line}; no map where both met the goal, so no cost comparison.")
            continue
        cost = "passes" if shared.passed else "fails"
        lines.append(
            f"{line}. Cost over the {len(shared.maps)} shared maps ({', '.join(shared.maps)}): "
            f"{shared.arm:.2f} ({shared.arm_runs} runs) against random's {shared.base:.2f} "
            f"({shared.base_runs} runs), {cost}."
        )
    return lines


def write_report(
    outcomes: Sequence[Outcome],
    cases: Sequence[MapCase],
    arms: Sequence[Arm],
    run_id: str,
    folder: Path = REPORTS,
) -> Path:
    ran = [o for o in outcomes if isinstance(o, Run)]
    skipped = [o for o in outcomes if isinstance(o, Skip)]
    spend = sum(o.spend for o in ran)
    path = folder / f"{datetime.date.today().isoformat()}-fix-agent.md"
    text = [
        "# Fix agent comparison",
        "",
        f"{len(ran)} runs on {len({o.case.name for o in ran})} maps, {len(skipped)} skipped; "
        f"the verdicts are below, the per-map table after them (`{run_id}`).",
        "",
        f"Recorded spend of these runs: ${spend:.4f}. Goal met: {GOAL_BAR}. Better than random: "
        f"{POOLED_BAR}; {COST_BAR}. Per-map gaps are detail.",
        "",
        "Verdicts (arm level; the gap pools all runs, the cost only the shared maps):",
        "",
        *verdict_lines(outcomes, cases, arms),
        "",
        *table_lines(outcomes, cases, arms),
    ]
    if edge := edge_lines(outcomes, cases, arms):
        text += [
            "",
            "Edge maps (detail; guard rows and the too-small box are outside the verdicts):",
            "",
            *edge,
        ]
    if skipped:
        reasons = sorted({f"{o.why}" for o in skipped})
        text += ["", "Skipped: " + "; ".join(reasons) + "."]
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(text) + "\n")
    return path


def with_round_budget(arms: list[Arm], round_usd: float | None) -> list[Arm]:
    """The arms with a non-default round budget in their name; the random arm keeps its key."""
    if round_usd is None or round_usd == ROUND_BUDGET_USD:
        return arms
    if round_usd <= 0:
        raise ValueError("--round-usd must be above 0")
    return [a if a.random else replace(a, round_usd=round_usd) for a in arms]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument(
        "--arms",
        nargs="+",
        default=["random", "haiku", "luna"],
        help="random, luna, haiku or <provider>:<model>[@low|@high|@none]",
    )
    ap.add_argument("--maps", nargs="+", help="map names (default: the eight eval maps)")
    ap.add_argument(
        "--edge", action="store_true", help="also run the ten edge-case maps (not in the default)"
    )
    ap.add_argument("--repeats", type=int, default=REPEATS)
    ap.add_argument("--run-id")
    ap.add_argument("--no-log", action="store_true", help="print only: no log lines, no report")
    ap.add_argument(
        "--live", action="store_true", help="paid: send the requests that have no recording"
    )
    ap.add_argument(
        "--round-usd",
        type=float,
        help="a fix round's spend cap, for a dearer model (default: the configured one)",
    )
    ap.add_argument("--cap", type=float, help="live: stop starting runs once this much is spent")
    ap.add_argument(
        "--model-host",
        help="where a local model runs: the machine of its rows in the log",
    )
    ap.add_argument("--recordings", type=Path, default=RECORDINGS)
    ap.add_argument("--games", type=Path, default=GAMES, help="the bots' finished games (a cache)")
    args = ap.parse_args(argv)
    args.games.parent.mkdir(parents=True, exist_ok=True)
    if args.live and (os.environ.get("MODEL_MODE") != "record" or not args.cap):
        raise SystemExit("--live makes paid calls: set MODEL_MODE=record and give --cap USD")
    try:
        arms = [parse_arm(a) for a in args.arms]
    except ValueError as error:
        raise SystemExit(str(error)) from None
    arms = [replace(a, host=args.model_host) if a.provider == "lmstudio" else a for a in arms]
    try:
        arms = with_round_budget(arms, args.round_usd)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    known = CASES + EDGE_CASES
    wanted = args.maps or [c.name for c in (known if args.edge else CASES)]
    cases = [c for c in known if c.name in wanted]
    unknown = set(args.maps or ()) - {c.name for c in known}
    if unknown:
        raise SystemExit(f"unknown maps {sorted(unknown)}; choose from {[c.name for c in known]}")
    flags = (" --live" if args.live else "") + f" --repeats {args.repeats}"
    if args.edge:
        flags += " --edge"
    if args.round_usd is not None and args.round_usd != ROUND_BUDGET_USD:
        flags += f" --round-usd {args.round_usd:g}"
    if args.model_host:
        flags += f' --model-host "{args.model_host}"'
    run_id = args.run_id or default_run_id(EVAL)
    outcomes = run_all(
        cases,
        arms,
        args.repeats,
        recordings=recordings_in(args.recordings),
        games=args.games,
        live=args.live,
        cap=args.cap or 0.0,
        record_games=True,
    )
    print("\n".join(table_lines(outcomes, cases, arms)))
    if edge := edge_lines(outcomes, cases, arms):
        print("\n" + "\n".join(edge))
    spent = sum(o.paid for o in outcomes)
    print(f"live spend (whole spend of the runs that sent a request): ${spent:.4f}")
    if not args.no_log:
        sha = commit()
        log([r for o in outcomes for r in run_rows(o, run_id, sha, flags)])
        log(summary_rows(outcomes, cases, arms, run_id, sha, flags))
        print(f"report: {write_report(outcomes, cases, arms, run_id)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
