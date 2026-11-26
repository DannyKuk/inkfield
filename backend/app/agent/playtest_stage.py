"""The playtest stage: the newest layout played by bots in batches, one progress tick per batch."""

import asyncio
from collections import Counter
from collections.abc import Callable
from typing import Any

import numpy as np

from app.bots import PlaytestResult, run
from app.bots.playtest import KillZones, SideResult, wilson
from app.layout import Layout

BATCHES = 4
ROUNDS_PER_BATCH = 100  # per arrangement; the sides are swapped for as many again
FAIR_BAND = (0.45, 0.55)  # the spawn_a side's share of decided rounds, both arrangements together

Progress = Callable[[float], None]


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
    return PlaytestResult(
        seed=parts[0].seed,
        rounds=normal.rounds,
        normal=normal,
        swapped=swapped,
        spawn_a_win_rate=spawn_a_wins / decided if decided else None,
        spawn_a_win_ci95=wilson(spawn_a_wins, decided),
        kills_near_x=_mean([(s.kills_near_x, s.kills) for s in sides]),
        first_contact_s=_mean([(s.first_contact_s, s.first_contact_rounds) for s in sides]),
        round_s=_mean([(s.round_s, s.rounds) for s in sides]) or 0.0,
        kill_zones=KillZones(zones.cell_m, zones.cols, zones.rows, counts),
        near_x_m=parts[0].near_x_m,
    )


def is_fair(result: PlaytestResult) -> bool:
    rate = result.spawn_a_win_rate
    return rate is not None and FAIR_BAND[0] <= rate <= FAIR_BAND[1]


async def playtest_layout(
    layout: dict[str, Any], round_no: int, on_progress: Progress
) -> dict[str, Any]:
    """Plays the layout and reports; `on_progress` gets the share done after each batch.

    Each fix round gets its own seeds, so a fix is not tuned to one set of dice. A batch runs
    in a thread so the event loop stays free; a cancel takes effect between batches.
    """
    parsed = Layout.model_validate(layout)
    parts: list[PlaytestResult] = []
    for i in range(BATCHES):
        seed = round_no * BATCHES + i
        parts.append(await asyncio.to_thread(run, parsed, ROUNDS_PER_BATCH, seed))
        on_progress((i + 1) / BATCHES)
    result = merge(parts)
    return {**result.to_dict(), "fair": is_fair(result)}
