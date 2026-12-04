"""The playtest stage: the newest layout played by bots in batches, one progress tick per batch."""

import asyncio
import json
import logging
import os
import signal
import sys
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from app.bots import PlaytestResult
from app.bots.playtest import KillZones, SideResult, likely_range, wilson
from app.layout import Layout

log = logging.getLogger(__name__)

BATCHES = 4
ROUNDS_PER_BATCH = 1000  # per arrangement; the sides are swapped for as many again
FAIR_BAND = (0.45, 0.55)  # for each of the three win shares in `is_fair`
BORDERLINE_ROUNDS = (
    4000  # per arrangement; a shorter play's range is too wide to call anything borderline
)
_EDGE_EPS = 1e-9  # a range edge at 0.45 counts as touching it
BACKEND_DIR = Path(__file__).resolve().parents[2]  # the child imports `app` from here
WORKER_ARGS = ("-m", "app.agent.playtest_worker")
BUDGET_S = 90.0  # a playtest within the size caps on 8 workers; the slowest map found: 44 s
TIMEOUT_S = 3 * BUDGET_S  # a backstop: only a broken or badly overloaded run trips it
READ_GRACE_S = 10.0  # after the child is gone, its output must end within this
STDERR_TAIL_BYTES = 2000  # of the child's stderr, kept for the log
TOO_LONG = "The bots took too long on this map; a smaller map or fewer long walls plays faster"
MAX_LINE_BYTES = 2**24  # one batch result per line; kill zones of a large map are tens of KB

Progress = Callable[[float], None]


class PlaytestError(Exception):
    """The bots stopped without a result; the message is short and safe to show in the UI."""


def _mean(pairs: list[tuple[float | None, float]]) -> float | None:
    """Mean of the values that exist, each counted `weight` times."""
    known = [(v, w) for v, w in pairs if v is not None and w > 0]
    total = sum(w for _, w in known)
    return sum(v * w for v, w in known) / total if total else None


def _merge_side(parts: list[SideResult]) -> SideResult:
    a, b = sum(p.a_wins for p in parts), sum(p.b_wins for p in parts)
    rounds = sum(p.rounds for p in parts)
    return SideResult(
        spawn=parts[0].spawn,
        rounds=rounds,
        a_wins=a,
        b_wins=b,
        draws=rounds - a - b,
        a_win_rate=a / (a + b) if a + b else None,
        a_win_ci95=wilson(a, a + b),
        kills=sum(p.kills for p in parts),
        kills_near_x=_mean([(p.kills_near_x, p.kills) for p in parts]),
        first_contact_s=_mean([(p.first_contact_s, p.first_contact_rounds) for p in parts]),
        first_contact_rounds=sum(p.first_contact_rounds for p in parts),
        round_s=_mean([(p.round_s, p.rounds) for p in parts]) or 0.0,
        endings=dict(sum((Counter(p.endings) for p in parts), Counter())),
    )


def merge(parts: list[PlaytestResult]) -> PlaytestResult:
    """One result from batches of the same layout, as if the rounds had been played together."""
    normal = _merge_side([p.normal for p in parts])
    swapped = _merge_side([p.swapped for p in parts])
    sides = (normal, swapped)
    spawn_a_wins = normal.a_wins + swapped.b_wins  # the spawn_a side, whichever team it was
    decided = sum(s.a_wins + s.b_wins for s in sides)
    zones = parts[0].kill_zones
    counts = np.sum([p.kill_zones.counts for p in parts], axis=0).tolist()
    share = spawn_a_wins / decided if decided else None
    versions = None
    if all(p.versions for p in parts) and len({len(p.versions) for p in parts}) == 1:
        versions = np.sum([p.versions for p in parts], axis=0).tolist()
    return PlaytestResult(
        seed=parts[0].seed,
        rounds=normal.rounds,
        normal=normal,
        swapped=swapped,
        spawn_a_win_rate=share,
        spawn_a_win_ci95=wilson(spawn_a_wins, decided),
        kills_near_x=_mean([(s.kills_near_x, s.kills) for s in sides]),
        first_contact_s=_mean([(s.first_contact_s, s.first_contact_rounds) for s in sides]),
        round_s=_mean([(s.round_s, s.rounds) for s in sides]) or 0.0,
        kill_zones=KillZones(zones.cell_m, zones.cols, zones.rows, counts),
        near_x_m=parts[0].near_x_m,
        capped=any(p.capped for p in parts),
        versions=versions,
        spawn_a_likely=likely_range(share, versions),
    )


def _get(play: Any, key: str) -> Any:
    return play.get(key) if isinstance(play, Mapping) else getattr(play, key, None)


def _rate(play: Any, arrangement: str) -> float | None:
    return _get(_get(play, arrangement), "a_win_rate")


def is_fair(result: Any) -> bool:
    """Team A's win share is in the band as laid out, with the sides swapped, and pooled.

    Pooled alone would let a bot-side bias (team A winning 60% in both) pass as 50%.
    `result` is a playtest result or its report."""
    rates = (_rate(result, "normal"), _rate(result, "swapped"), _get(result, "spawn_a_win_rate"))
    return all(r is not None and FAIR_BAND[0] <= r <= FAIR_BAND[1] for r in rates)


def is_borderline_bar(play: Any, arrangement: str) -> bool:
    """The bar's likely range holds 45% or 55%, in a play long enough to trust the range."""
    rounds = _get(play, "rounds")
    if rounds is None or rounds < BORDERLINE_ROUNDS or _rate(play, arrangement) is None:
        return False
    interval = _get(_get(play, arrangement), "a_win_ci95")
    return bool(interval) and any(
        interval[0] - _EDGE_EPS <= edge <= interval[1] + _EDGE_EPS for edge in FAIR_BAND
    )


def is_borderline_range(play: Any) -> bool:
    """The likely range of the share over the map's versions holds 45% or 55%, in a play long
    enough to trust it: a nudge of X or a spawn could flip the verdict."""
    rounds = _get(play, "rounds")
    likely = _get(play, "spawn_a_likely")
    if rounds is None or rounds < BORDERLINE_ROUNDS or not likely:
        return False
    return any(likely[0] - _EDGE_EPS <= edge <= likely[1] + _EDGE_EPS for edge in FAIR_BAND)


def is_borderline(play: Any) -> bool:
    """Another playtest could flip the verdict: the likely range holds a band edge, a fair play
    has a borderline bar, or an unfair play has every out-of-band bar borderline (pooled lies
    between the bars, so of the shares' own ranges the bars decide)."""
    rates = {a: _rate(play, a) for a in ("normal", "swapped")}
    if any(rate is None for rate in rates.values()):
        return False
    if is_borderline_range(play):
        return True
    flags = {a: is_borderline_bar(play, a) for a in rates}
    if is_fair(play):
        return any(flags.values())
    out = [flags[a] for a, rate in rates.items() if not FAIR_BAND[0] <= rate <= FAIR_BAND[1]]
    return bool(out) and all(out)


def _from_dict(data: dict[str, Any]) -> PlaytestResult:
    return PlaytestResult(
        **{
            **data,
            "normal": SideResult(**data["normal"]),
            "swapped": SideResult(**data["swapped"]),
            "kill_zones": KillZones(**data["kill_zones"]),
        }
    )


def _stop(proc: asyncio.subprocess.Process) -> None:
    """Kills the child and the bots' pool under it (one process group)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:  # already gone, or a zombie group leader (PermissionError on macOS)
        pass


async def _read_results(
    proc: asyncio.subprocess.Process, count: int, on_progress: Progress
) -> list[PlaytestResult]:
    """One result per line until the pipe closes; anything else is an unreadable result."""
    assert proc.stdout
    parts: list[PlaytestResult] = []
    try:
        while line := await proc.stdout.readline():
            parts.append(_from_dict(json.loads(line)))
            on_progress(len(parts) / count)
    except ValueError, TypeError, KeyError:  # bad JSON, wrong fields, a line over the limit
        raise PlaytestError("The bots sent an unreadable result") from None
    return parts


async def _keep_tail(stream: asyncio.StreamReader, tail: bytearray) -> None:
    """Drains the child's stderr (a full pipe would stall it), keeping its last bytes."""
    while chunk := await stream.read(4096):
        tail += chunk
        del tail[:-STDERR_TAIL_BYTES]


async def _play_batches(
    layout: dict[str, Any], seeds: list[int], on_progress: Progress
) -> list[PlaytestResult]:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        *WORKER_ARGS,
        cwd=BACKEND_DIR,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
        limit=MAX_LINE_BYTES,
    )
    assert proc.stdin and proc.stdout and proc.stderr
    job = {"layout": layout, "rounds": ROUNDS_PER_BATCH, "seeds": seeds}
    proc.stdin.write(json.dumps(job).encode())
    proc.stdin.close()
    tail = bytearray()
    reader = asyncio.ensure_future(_read_results(proc, len(seeds), on_progress))
    waiter = asyncio.ensure_future(proc.wait())
    drain = asyncio.ensure_future(_keep_tail(proc.stderr, tail))
    parts: list[PlaytestResult] = []
    problem = None
    try:
        done, _ = await asyncio.wait(
            {reader, waiter}, timeout=TIMEOUT_S, return_when=asyncio.FIRST_COMPLETED
        )
        if not done:
            problem = TOO_LONG
        elif reader in done and reader.exception():
            problem = str(reader.exception())
        else:
            if waiter in done:
                # Pool workers that outlive the child hold the result pipe open: end them.
                _stop(proc)
            parts = await asyncio.wait_for(reader, READ_GRACE_S)
            code = await waiter
            if code != 0 or len(parts) != len(seeds):
                problem = f"The bots stopped with exit code {code}"
    except PlaytestError as error:
        problem = str(error)
    except TimeoutError:
        problem = "The bots stopped without a result"
    finally:  # also on a cancel: no bots left running
        if proc.returncode is None or not waiter.done():
            _stop(proc)
        for task in (reader, waiter):
            task.cancel()
        await proc.wait()
        await asyncio.wait({drain}, timeout=READ_GRACE_S)
        drain.cancel()
    if problem:
        log.warning("playtest failed (%s): %s", problem, tail.decode(errors="replace"))
        raise PlaytestError(problem)
    return parts


async def playtest_layout(
    layout: dict[str, Any], round_no: int, on_progress: Progress
) -> dict[str, Any]:
    """Plays the layout and reports; `on_progress` gets the share done after each batch.

    The bots run in a child process in their own process group, so a cancel, timeout or crash
    kills them all at once. Each fix round gets its own seeds, so a fix is not tuned to one dice.
    """
    Layout.model_validate(layout)  # a bad layout fails here, not in the child
    seeds = [round_no * BATCHES + i for i in range(BATCHES)]
    result = merge(await _play_batches(layout, seeds, on_progress))
    report = result.to_dict()
    del report["seed"]  # only the first batch's: the batches say them all
    for arrangement in ("normal", "swapped"):
        report[arrangement]["borderline"] = is_borderline_bar(result, arrangement)
    batches = [{"seed": s, "rounds": ROUNDS_PER_BATCH} for s in seeds]
    return {
        **report,
        "batches": batches,
        "fair": is_fair(result),
        "borderline": is_borderline(result),
    }
