"""The fix-memory eval: mirrored planted maps, memory off and on, a frozen seed store.

`uv run python -m tests.eval_fix_memory check` costs nothing: seeds, mirrors, start numbers, the
lookup preview. `run` replays the recordings and stops at the first request it lacks; paid only
with `MODEL_MODE=record ... run --live`, under a spend cap. Arguments: `--help`.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any

import httpx

from app.agent import fix_stage, scene_stage
from app.evals.results import append_result, default_run_id
from app.fixes.outcome import FAR_POINTS
from app.fixes.propose import BUDGET_STOP, MAX_OUTPUT_TOKENS, ROUND_BUDGET_USD
from app.fixes.rank import gap as play_gap
from app.layout import Layout
from app.llm.cost import load_prices, load_reserve, price_of
from app.llm.factory import make_llm
from app.llm.recording import Cassette, ReplayMiss, replay_transport, request_key
from app.memory.fix_text import fix_line
from app.memory.lookup import NUMBER
from app.memory.problem import Roles, problem_of
from app.memory.record import map_id
from app.memory.service import FixMemory
from app.memory.store import FixStore
from app.settings import Settings
from tests.fix_runs import FIXTURES, FixRun, fix_run, load_map
from tests.record_fix_runs import _no_blender
from tests.replay import replay_settings

EVAL_DIR = FIXTURES / "memory_eval"  # outside fixtures/recorded: the tests never index it
GAMES = EVAL_DIR / "bot_games.json"  # the variants' bot games, apart from the tests' fixture
SEEDS = ("paper", "no-cover-a", "x-near-b")  # the recorded runs; their counts come from the replay
VARIANTS = {"no-cover-b": "no-cover-a", "x-near-a": "x-near-b"}  # variant -> original
CASES = {"no-cover-b": "no_cover_on_b", "x-near-a": "x_near_a"}  # the log's names
ARMS = ("off", "on")  # off first: the on arm replays what the two arms share
NEVER = 5  # rounds to the goal when it is never met
CAP_USD = 0.25
LUNA = "openai/gpt-6-luna"
UNSAVED = "unsaved_costs.jsonl"  # under the recordings: what was billed for an answer not saved


def flip(value: float, width: float) -> float:
    return round(width - value, 6)


def mirror(layout: Mapping[str, Any]) -> dict[str, Any]:
    """Left to right (x -> width - x) with the spawn letters swapped: the problem moves to the
    other side and the spawns stay where the original's were."""
    width = layout["size_m"][0]

    def at(p: list[float]) -> list[float]:
        return [flip(p[0], width), p[1]]

    out = json.loads(json.dumps(layout))
    for wall in out["walls"]:
        wall["a"], wall["b"] = at(wall["a"]), at(wall["b"])
    for cover in out["covers"]:
        cover["points"] = [at(p) for p in reversed(cover["points"])]  # same winding as before
    marks = {k: at(p) for k, p in layout["markers"].items()}
    marks["spawn_a"], marks["spawn_b"] = marks["spawn_b"], marks["spawn_a"]
    out["markers"] = marks
    out["outside"] = [at(p) for p in layout.get("outside", [])]
    return out


def variant_map(name: str) -> dict[str, Any]:
    return mirror(load_map(VARIANTS[name]))


def _no_variant_in_seed() -> None:
    seed_ids = {map_id(load_map(n)) for n in SEEDS}
    for name in VARIANTS:
        assert map_id(variant_map(name)) not in seed_ids, f"{name} has a seed map's id"


class Seeder(FixMemory):
    """Writes every approved fix and looks nothing up: the seed runs' requests stay as recorded."""

    def similar(self, **_: Any) -> list[str]:
        return []


class Frozen(FixMemory):
    """Reads the seed and never writes: no run sees another run's fixes."""

    def begin(self, **_: Any) -> None:
        return None


@dataclass
class Tally:
    """What the eval spends and sees, over every run; `spent` is the live Luna spend."""

    cap: float
    prior: float = 0.0  # what earlier invocations paid, from their recordings
    spent: float = field(init=False)  # prior + this invocation's: what the cap is held against
    broken: str | None = None  # a paid answer that cannot be counted: nothing more is sent
    needed: list[str] = field(default_factory=list)  # keys of requests that had no recording
    capped: bool = False
    label: str = ""
    round_no: int = 0
    requests: dict[tuple[str, int], int] = field(default_factory=dict)
    live: dict[tuple[str, int], float] = field(default_factory=dict)
    sent: dict[str, int] = field(default_factory=dict)  # per run label: requests sent live
    seconds: dict[tuple[str, int], float] = field(default_factory=dict)
    notes: dict[tuple[str, int], Note] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.spent = self.prior

    @property
    def stopped(self) -> bool:
        return bool(self.needed) or self.capped or self.broken is not None

    def paid_in(self, label: str) -> float:
        return sum(cost for (name, _), cost in self.live.items() if name == label)

    def book(self, seconds: float, cost: float = 0.0) -> None:
        k = (self.label, self.round_no)
        self.requests[k] = self.requests.get(k, 0) + 1
        self.seconds[k] = self.seconds.get(k, 0.0) + seconds
        self.live[k] = self.live.get(k, 0.0) + cost
        self.spent += cost


class CapReached(Exception):
    """The next request could push the live spend past the cap; it is not sent."""


class CostMissing(RuntimeError):
    """A paid answer without `usage.cost`: the spend cannot be counted, so the eval stops."""


def _is_answer(body: Any) -> bool:
    """A completion: it has `choices` and no `error` (a provider can send an error with a 200)."""
    return isinstance(body, dict) and "choices" in body and "error" not in body


def _ok(record: Mapping[str, Any]) -> bool:
    return 200 <= record["http"]["status"] < 300


class EvalTransport(httpx.BaseTransport):
    """Replays a recorded 2xx answer; sends a new request and saves its 2xx answer only when
    live, within the cap. An error answer is never saved and never replayed."""

    def __init__(
        self,
        cassette: Cassette,
        tally: Tally,
        live: bool,
        worst: float,
        inner: httpx.BaseTransport | None = None,
        ledger: Path | None = None,
    ) -> None:
        self.cassette, self.tally, self.live, self.worst = cassette, tally, live, worst
        self.ledger = ledger
        self.replay = replay_transport(cassette)
        self.inner = inner or httpx.HTTPTransport()

    def _unsaved(self, key: str, cost: float, why: str) -> None:
        """Appends a billed cost that no recording holds, so a later run still counts it."""
        if self.ledger is not None and cost:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a") as out:
                out.write(json.dumps({"key": key, "cost": cost, "why": why}) + "\n")

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        key = request_key(body)
        if (found := self.cassette.get(key)) and _ok(found):
            self.tally.book(float(found.get("seconds") or 0.0))
            return self.replay.handle_request(request)
        if not self.live:
            if key not in self.tally.needed:
                self.tally.needed.append(key)
            raise ReplayMiss(key, str(body.get("model")), self.cassette.folder)
        if self.tally.broken is not None:
            raise CostMissing(self.tally.broken)
        if self.tally.spent + self.worst > self.tally.cap:
            self.tally.capped = True
            raise CapReached(f"${self.tally.spent:.4f} spent, cap ${self.tally.cap}")
        self.tally.sent[self.tally.label] = self.tally.sent.get(self.tally.label, 0) + 1
        started = time.monotonic()
        response = self.inner.handle_request(request)
        response.read()
        seconds = time.monotonic() - started
        if not 200 <= response.status_code < 300:
            return response  # a 429 or a 5xx is not this request's answer: not saved
        try:
            answer = json.loads(response.content)
        except ValueError:
            return response  # a 2xx that is not JSON is no answer either
        usage = answer.get("usage") if isinstance(answer, dict) else None
        cost = usage.get("cost") if isinstance(usage, dict) else None
        if not _is_answer(answer):
            # An error object in a 200 is not this request's answer: not saved. A bill on it counts.
            if cost:
                self.tally.book(seconds, float(cost))
                self._unsaved(key, float(cost), "billed, not an answer")
                print(f"  billed, not an answer: ${float(cost):.6f}", flush=True)
            return response
        self.tally.book(seconds, float(cost or 0.0))  # counted first: the cap holds if saving fails
        if cost is not None:
            print(f"  live request: ${float(cost):.6f}, total ${self.tally.spent:.6f}", flush=True)
        try:
            self.cassette.record(request.url.path, body, response.status_code, answer, seconds)
        except Exception as error:
            self.tally.broken = f"the paid answer {key} could not be saved ({type(error).__name__})"
            self._unsaved(key, float(cost or 0.0), "billed, not saved")
            raise
        if cost is None:
            self.tally.broken = f"the paid answer {key} has no usage.cost"
            raise CostMissing(self.tally.broken)
        return response


@dataclass
class Note:
    """What a round held that the question does not: the calls, the refusals, what was shown."""

    found: Any  # the FixRound; None when the round did not finish
    layout: Mapping[str, Any]
    check: Mapping[str, Any]
    playtest: Mapping[str, Any]
    past_fixes: list[str]


@contextmanager
def watching(tally: Tally) -> Iterator[None]:
    """Keeps every round's FixRound, and which round the requests belong to."""
    real = fix_stage.run_fix_round

    def wrapped(run_id, round_no, layout, check_report, playtest, **kw):
        tally.round_no = round_no
        past = list(kw.get("past_fixes") or [])
        note = Note(None, layout, check_report, playtest, past)
        tally.notes[tally.label, round_no] = (
            note  # kept when the round raises (a missing recording)
        )
        note.found = real(run_id, round_no, layout, check_report, playtest, **kw)
        return note.found

    fix_stage.run_fix_round = wrapped
    try:
        yield
    finally:
        fix_stage.run_fix_round = real


@contextmanager
def luna_through(transport: httpx.BaseTransport) -> Iterator[None]:
    real = fix_stage.luna
    fix_stage.luna = lambda s: (
        lambda ledger: make_llm(s, ledger=ledger, http_client=httpx.Client(transport=transport))
    )
    try:
        yield
    finally:
        fix_stage.luna = real


@contextmanager
def no_blender() -> Iterator[None]:
    real = scene_stage.build_in_blender_async
    scene_stage.build_in_blender_async = _no_blender
    try:
        yield
    finally:
        scene_stage.build_in_blender_async = real


FIX_LINE_TAIL = re.compile(r"Fix: (.*?)\. After:")


def shown_kinds(lines: list[str]) -> set[str]:
    """The kind of each shown fix: its line with the numbers masked, as the lookup counts kinds."""
    return {NUMBER.sub("#", m.group(1)) for line in lines if (m := FIX_LINE_TAIL.search(line))}


def kind_of_actions(note: Note, round_no: int, actions: list[Any]) -> str:
    """The kind of fix a list of actions is, in the words a record would have."""
    before = Layout.model_validate(note.layout)
    loser = problem_of(before, note.check, note.playtest, round_no)["losing_side"]
    return NUMBER.sub("#", fix_line(before, actions, note.check, Roles(loser)))


def round_facts(note: Note | None, round_no: int, approved: dict | None) -> dict[str, Any]:
    if note is None or note.found is None:
        return {}
    found = note.found
    calls = found.calls
    kinds = shown_kinds(note.past_fixes)
    first = (
        [kind_of_actions(note, round_no, p.actions) for p in calls[0].proposals] if calls else []
    )
    facts: dict[str, Any] = {
        "proposer_calls": len(calls),
        "call1_found_card": bool(found.goal_met and len(calls) == 1),
        "refusals": len(found.refusals),
        "cards": len(found.options),
        "shown": len(note.past_fixes),
        "call1_kind_shown": (any(k in kinds for k in first) if kinds else None),
        "stopped": found.stopped,
    }
    if approved is not None and found.options:
        facts["change_cost"] = found.options[0].get("cost")
        kind = kind_of_actions(note, round_no, _parse(round_no, found.options[0]["actions"]))
        facts["approved_kind_shown"] = (kind in kinds) if kinds else None
    return facts


def _parse(round_no: int, actions: list[dict[str, Any]]) -> list[Any]:
    from app.fixes.actions import parse_actions

    return parse_actions(round_no, actions)


def start_of(note: Note) -> dict[str, Any]:
    """The map as drawn, from what round 1 was given: the bots' start numbers."""
    play, rules = note.playtest, note.check["rules"]
    failing = [r["id"] for r in rules if r["kind"] == "must" and not r["passed"]]
    shares = [play["normal"]["a_win_rate"], play["swapped"]["a_win_rate"], play["spawn_a_win_rate"]]
    return {
        "failing_must": failing,
        "shares_pct": [round(x * 100, 1) for x in shares],
        "gap": round(play_gap(play), 1),
        "fair": play["fair"],
    }


def misses_of(step) -> int:
    if step.fair:
        return len(step.failing)
    return len(step.failing) + (2 if step.gap > FAR_POINTS + 1e-9 else 1)


def error_stop(stopped: str | None) -> bool:
    """A call ended without an answer for any reason but the round's budget (which the product
    does too); a stop of a kind not known yet counts as an error."""
    return stopped is not None and stopped != "" and not stopped.startswith(BUDGET_STOP)


def summarise(
    name: str, arm: str, repeat: int, done: FixRun, tally: Tally, start_label: str
) -> dict[str, Any]:
    rounds, goal = [], None
    for step in done.steps[1:]:
        key = (start_label, step.round)
        note = tally.notes.get(key)
        approved = {"label": step.approved} if step.approved else None
        rounds.append(
            {
                "round": step.round,
                "requests": step.requests,
                "spend_usd": round(step.cost_usd, 6),
                "live_usd": round(tally.live.get(key, 0.0), 6),
                "luna_seconds": round(tally.seconds.get(key, 0.0), 1),
                "approved": step.approved,
                "problem": step.problem,
                "gap": round(step.gap, 1),
                "failing": step.failing,
                **round_facts(note, step.round, approved),
            }
        )
        if goal is None and step.goal_met:
            goal = step.round
    last = done.steps[-1]
    failed = [r["round"] for r in rounds if error_stop(r.get("stopped"))]
    budget = [r["round"] for r in rounds if r.get("stopped") and r["round"] not in failed]
    return {
        "map": name,
        "arm": arm,
        "repeat": repeat,
        "valid": not failed and not tally.stopped,
        "failed_rounds": failed,  # an error stopped a call there: the run is not comparable
        "budget_stopped_rounds": budget,  # the round's budget ran out: an ordinary outcome
        "status": str(done.status),
        "rounds_to_goal": goal if goal is not None else NEVER,
        "goal_met": goal is not None,
        "misses_end": misses_of(last),
        "gap_end": round(last.gap, 1),
        "requests": sum(r["requests"] for r in rounds),
        "spend_usd": round(sum(r["spend_usd"] for r in rounds), 6),
        "live_usd": round(tally.paid_in(start_label), 6),
        "sent": tally.sent.get(start_label, 0),
        "luna_seconds": round(sum(r["luna_seconds"] for r in rounds), 1),
        "refusals": sum(r.get("refusals", 0) for r in rounds),
        "change_cost": round(sum(r.get("change_cost") or 0 for r in rounds), 2),
        "start": start_of(tally.notes[start_label, 1]) if (start_label, 1) in tally.notes else None,
        "rounds": rounds,
    }


def worst_request(settings: Settings) -> float:
    return max(load_reserve(), price_of(settings.model, 3000, MAX_OUTPUT_TOKENS, load_prices()))


def incomplete(
    name: str, arm: str, repeat: int, why: str, start: Any, tally: Tally | None = None
) -> dict[str, Any]:
    label = f"{name}/{arm}/{repeat}"
    return {
        "map": name,
        "arm": arm,
        "repeat": repeat,
        "valid": False,
        "stopped": why,
        "start": start,
        "live_usd": round(tally.paid_in(label), 6) if tally else 0.0,
        "sent": tally.sent.get(label, 0) if tally else 0,
    }


def one_run(
    name: str,
    arm: str,
    repeat: int,
    layout: dict[str, Any],
    memory: FixMemory,
    settings: Settings,
    transport: EvalTransport,
    tally: Tally,
    say: Callable[[str], None],
) -> dict[str, Any]:
    label = f"{name}/{arm}/{repeat}"
    tally.label, tally.round_no = label, 0
    round_worst = ROUND_BUDGET_USD + transport.worst  # the cap is checked before each request

    def may_start(n: int) -> bool:
        if tally.needed or tally.broken is not None:
            return False
        if transport.live and tally.spent + round_worst > tally.cap:
            tally.capped = True
            say(f"BLOCKED before round {n}: ${tally.spent:.4f} + ${round_worst:.4f} > cap")
            return False
        return True

    if not may_start(1):
        return incomplete(name, arm, repeat, "cap" if tally.capped else "no recording", None, tally)
    GAMES.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, luna_through(transport):
        update = {"data_dir": Path(tmp), "fix_rounds": "luna"}
        try:
            done = fix_run(
                layout,
                settings.model_copy(update=update),
                may_start=may_start,
                say=lambda line: say(f"  {line}"),
                memory=memory,
                games=GAMES,
                record_games=True,
            )
        except Exception as error:
            if tally.broken is not None:  # a paid answer could not be saved or counted
                return incomplete(name, arm, repeat, tally.broken, None, tally)
            if not isinstance(error, ReplayMiss):
                raise
            # A request with no recording: the run ends here
            note = tally.notes.get((label, 1))
            return incomplete(
                name, arm, repeat, "no recording", start_of(note) if note else None, tally
            )
    if tally.broken is not None:
        return incomplete(name, arm, repeat, tally.broken, None, tally)
    return summarise(name, arm, repeat, done, tally, label)


def seed(store: Path, embedder: Callable[[], Any] | None, say: Callable[[str], None]) -> dict:
    """Replays the three recorded runs with writes on and lookups off into `store`."""
    if store.exists():
        shutil.rmtree(store)
    starts: dict[str, str] = {}
    approved = 0
    for name in SEEDS:
        with tempfile.TemporaryDirectory() as tmp, no_blender():
            settings = replay_settings(data_dir=Path(tmp), fix_rounds="luna")
            done = fix_run(load_map(name), settings, memory=Seeder(store, embedder))
        got = sum(s.requests for s in done.steps)
        approved += sum(1 for s in done.steps if s.approved)
        starts[name] = done.steps[0].line()
        say(f"seed {name}: {got} requests, goal met: {done.steps[-1].goal_met}")
    records = FixStore(store, _Plain(embedder))._open().get(include=["metadatas"])
    helped = [json.loads(m["record"]) for m in records["metadatas"] if m["helped"]]
    assert len(helped) == approved == len(records["ids"]), (
        f"{len(helped)} helped of {len(records['ids'])} stored, expected {approved}"
    )
    names = {map_id(load_map(n)): n for n in SEEDS}
    labels = sorted(f"{names[r['map_id']]} round {r['round']}" for r in helped)
    say(f"seed store: {len(helped)} approved fixes: " + ", ".join(labels))
    return {"records": labels, "starts": starts}


class _Plain:
    """Never asked to embed: the store is only read here."""

    def __init__(self, make: Callable[[], Any] | None) -> None:
        self.make = make

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise AssertionError("not for embedding")


def settings_for(live: bool, folder: Path) -> Settings:
    if live:
        if os.environ.get("MODEL_MODE") != "record":
            raise SystemExit("--live makes paid calls: also set MODEL_MODE=record")
        pinned = {  # the environment never moves a paid call off Luna, nor adds one
            "recordings_dir": folder,
            "scene_dressing": "off",
            "llm_provider": "openrouter",
            "model": LUNA,
        }
        return Settings().model_copy(update=pinned)
    return replay_settings(recordings_dir=folder)


def paid_before(recordings: Path, strict: bool) -> float:
    """What the recordings under `recordings` cost: every earlier invocation's paid answers.
    `strict`: a saved answer without `usage.cost` is an error, not a free one."""
    total = 0.0
    for path in sorted(recordings.rglob("*.json")):
        record = json.loads(path.read_text())
        if not (isinstance(record, dict) and "key" in record and _ok(record)):
            continue
        cost = (record.get("usage") or {}).get("cost")
        if cost is None and strict:
            raise RuntimeError(f"{path.name} has no usage.cost: its spend cannot be counted")
        total += float(cost or 0.0)
    ledger = recordings / UNSAVED
    if ledger.is_file():
        total += sum(json.loads(line)["cost"] for line in ledger.read_text().splitlines() if line)
    return round(total, 9)


def cassette_for(settings: Settings) -> Cassette:
    keys = (settings.openrouter_api_key, settings.anthropic_api_key)
    return Cassette(settings.recordings_dir, [k.get_secret_value() for k in keys if k])


def run_eval(
    store: Path,
    recordings: Path,
    repeats: int,
    live: bool,
    cap: float,
    embedder: Callable[[], Any] | None,
    say: Callable[[str], None],
    out: Path | None = None,
) -> dict[str, Any]:
    """Every run in order. `out`: where the results go, also when a crash ends the eval."""
    _no_variant_in_seed()
    seeded = seed(store, embedder, say)
    prior = paid_before(recordings, strict=live)
    tally = Tally(cap, prior=prior)
    runs: list[dict[str, Any]] = []

    def result(stop: str | None) -> dict[str, Any]:
        return {
            "mode": "live" if live else "replay",
            "cap_usd": cap,
            "paid_total_usd": round(tally.spent, 6),  # every invocation's: the real bill
            "paid_this_invocation_usd": round(tally.spent - prior, 6),
            "stopped": stop,
            "seed": seeded,
            "runs": runs,
        }

    try:
        with watching(tally), no_blender():
            for repeat in range(1, repeats + 1):  # one recordings folder per repeat
                settings = settings_for(live, recordings / f"rep{repeat}")
                cassette = cassette_for(settings)
                transport = EvalTransport(
                    cassette, tally, live, worst_request(settings), ledger=recordings / UNSAVED
                )
                for name in VARIANTS:
                    layout = variant_map(name)
                    for arm in ARMS:
                        memory = (
                            Frozen(store, embedder, exclude_map_ids={map_id(layout)})
                            if arm == "on"
                            else FixMemory(None)
                        )
                        say(f"{name} / memory {arm} / repeat {repeat}")
                        args = (name, arm, repeat, layout, memory, settings, transport, tally, say)
                        runs.append(one_run(*args))
                        if tally.stopped:
                            break
                    if tally.stopped:
                        break
                if tally.stopped:
                    break
    except BaseException as error:  # what was paid is on disk even when the eval crashes
        if out is not None:
            write_results(result(f"crashed: {type(error).__name__}"), out)
        raise
    stop = None
    if tally.needed:
        stop = f"stopped: no recording for request {tally.needed[0]} (in {runs[-1]['map']}, "
        stop += f"{runs[-1]['arm']}, repeat {runs[-1]['repeat']}); run with --live to record it"
    elif tally.broken:
        stop = f"stopped: {tally.broken}"
    elif tally.capped:
        stop = f"stopped: the ${cap} cap would be passed (${tally.spent:.4f} spent)"
    return result(stop)


def _mean(values: list[float]) -> float:
    return round(mean(values), 4) if values else 0.0


def markdown(result: Mapping[str, Any]) -> str:
    rows = [
        f"Luna paid: ${result['paid_total_usd']:.4f} in all invocations "
        f"(${result['paid_this_invocation_usd']:.4f} in this one), cap ${result['cap_usd']}. "
        "Spend is what the run's requests cost; paid is what was billed live.",
        "",
        "| Map | Memory | Repeat | Rounds to goal | Misses at end | Requests | Spend | Paid |"
        " Luna s | Refusals | Call 1 found a card | Shown, round by round |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in result["runs"]:
        if "rounds" not in r:
            why = f"stopped: {r['stopped']}"
            rows.append(f"| {r['map']} | {r['arm']} | {r['repeat']} | {why} | | | | | | | | |")
            continue
        rounds = r["rounds"]
        found = ", ".join(str(x["round"]) for x in rounds if x.get("call1_found_card")) or "-"
        shown = " ".join(str(x.get("shown", 0)) for x in rounds)
        goal = r["rounds_to_goal"] if r["goal_met"] else f"{NEVER} (never)"
        flag = "" if r["valid"] else f" (not comparable: round {r['failed_rounds']} failed)"
        rows.append(
            f"| {r['map']} | {r['arm']} | {r['repeat']} | {goal}{flag} | {r['misses_end']} | "
            f"{r['requests']} | ${r['spend_usd']:.4f} | ${r['live_usd']:.4f} | "
            f"{r['luna_seconds']} | {r['refusals']} | {found} | {shown or '-'} |"
        )
    rows += [
        "",
        "| Map | Memory | Comparable runs | Requests | Spend | Rounds to goal | Refusals |",
    ]
    rows += ["|---|---|---|---|---|---|---|"]
    for name in VARIANTS:
        for arm in ARMS:
            every = [r for r in result["runs"] if r["map"] == name and r["arm"] == arm]
            got = [r for r in every if r["valid"]]
            if every:
                rows.append(
                    f"| {name} | {arm} | {len(got)} of {len(every)} | "
                    f"{_mean([r['requests'] for r in got])} | "
                    f"${_mean([r['spend_usd'] for r in got]):.4f} | "
                    f"{_mean([r['rounds_to_goal'] for r in got])} | "
                    f"{_mean([r['refusals'] for r in got])} |"
                )
    return "\n".join(rows) + "\n"


def log_rows(result: Mapping[str, Any], run_id: str, sha: str) -> list[dict[str, Any]]:
    """One row per measure and run; a run that did not finish gets one `stopped` row."""
    rows: list[dict[str, Any]] = []
    for r in result["runs"]:
        paid = r.get("live_usd", 0.0)
        live = r.get("sent", 0) > 0 or paid > 0
        case = CASES[r["map"]]
        base = {
            "date": datetime.date.today().isoformat(),
            "commit": sha,
            "eval": "fix-memory",
            "run_id": f"{run_id}-{case}-{r['arm']}-{r['repeat']}",
            "arm": f"{LUNA}, memory {r['arm']}",
            "provider": "openrouter",
            "case": case,
            "command": "cd backend && uv run python -m tests.eval_fix_memory run",
            "mode": "live" if live else "replay",
        }
        if not r["valid"]:
            stopped = {"metric": "stopped", "value": 1, "unit": "runs", "passed": False}
            rows.append({**base, **stopped, "cost_usd": paid if live else None})
            continue
        goal = r["rounds_to_goal"]
        rows += [
            {**base, "metric": "rounds_to_goal", "value": goal, "unit": "rounds",
             "pass_bar": "goal met within 4 rounds (never = 5)", "passed": goal < NEVER,
             "cost_usd": paid if live else None},
            {**base, "metric": "requests", "value": r["requests"], "unit": "requests"},
            {**base, "metric": "refusals", "value": r["refusals"], "unit": "refusals"},
        ]  # fmt: skip
    return rows


def sha_of_head() -> str:
    cmd = ["git", "rev-parse", "--short=8", "HEAD"]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def write_results(result: Mapping[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    (out / "results.md").write_text(markdown(result))


def preview(store: Path, embedder: Callable[[], Any] | None, say: Callable[[str], None]) -> dict:
    """The memory arm's lookups on each variant as drawn, rounds 1 to 4: $0, nothing recorded."""
    out: dict[str, Any] = {}
    tally = Tally(0.0)
    with tempfile.TemporaryDirectory() as tmp, watching(tally), no_blender():
        settings = replay_settings(recordings_dir=Path(tmp) / "none")
        transport = EvalTransport(cassette_for(settings), tally, False, 0.0)
        for name in VARIANTS:
            layout = variant_map(name)
            memory = Frozen(store, embedder, exclude_map_ids={map_id(layout)})
            tally.needed.clear()
            run = one_run(name, "on", 0, layout, memory, settings, transport, tally, say)
            note = tally.notes[f"{name}/on/0", 1]
            shown = {}
            for n in range(1, 5):
                lines = memory.similar(
                    run_id="preview",
                    round_no=n,
                    layout=note.layout,
                    check=note.check,
                    playtest=note.playtest,
                )
                shown[n] = lines
                say(f"{name} round {n}: {len(lines)} past fixes shown")
                for line in lines:
                    say(f"    {line}")
            out[name] = {"start": run["start"], "map_id": map_id(layout), "shown": shown}
    return out


def _real_embedder(embedder: Callable[[], Any] | None):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    return embedder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "run"])
    parser.add_argument("--live", action="store_true", help="paid: needs MODEL_MODE=record")
    parser.add_argument("--cap", type=float, default=CAP_USD, help="live spend cap in USD")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--work-dir", type=Path, help="the seed store; default a temp folder")
    parser.add_argument("--recordings", type=Path, default=EVAL_DIR / "recorded")
    parser.add_argument(
        "--out", type=Path, help="results folder (default: the eval folder if live)"
    )
    parser.add_argument("--no-log", action="store_true", help="do not append to the results log")
    args = parser.parse_args(argv)
    _real_embedder(None)
    work = args.work_dir or Path(tempfile.mkdtemp(prefix="fix-memory-eval-"))
    store = work / "fix-memory"
    say = lambda line: print(line, flush=True)  # noqa: E731
    if args.command == "check":
        seed(store, None, say)
        shown = preview(store, None, say)
        print(json.dumps({k: v["start"] for k, v in shown.items()}, indent=2))
        seed(work / "fix-memory-again", None, say)
        same = preview(work / "fix-memory-again", None, lambda _: None) == shown
        print(f"seeded twice: the same past fixes shown in every round: {same}")
        return 0 if same else 1
    out = args.out or (EVAL_DIR if args.live else work)
    result = run_eval(store, args.recordings, args.repeats, args.live, args.cap, None, say, out)
    write_results(result, out)
    if not args.no_log:
        run_id, sha = default_run_id("fix-memory"), sha_of_head()
        for row in log_rows(result, run_id, sha):
            append_result(row)
    print(markdown(result))
    print(
        f"paid ${result['paid_total_usd']:.6f} in all invocations, "
        f"${result['paid_this_invocation_usd']:.6f} in this one, cap ${args.cap} | results in {out}"
    )
    if result["stopped"]:
        print(result["stopped"])
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
