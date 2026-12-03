"""One recorded round for the watch view: which rounds to offer, and a round's frames."""

import math
from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock

from app.bots.playtest import _kept_arenas, round_seeds
from app.bots.sim import DT, HP, RoundResult, play_round
from app.layout import Layout

MAX_FRAMES = 200  # a round has up to 360 ticks; a long one is sampled at every second tick or so
PER_SIDE = 2  # rounds offered per winning side
SCAN_PAIRS = 12  # pairs looked through for them
POINT_DECIMALS = 1  # 10 cm on the drawing
SIDES = ("spawn_a", "spawn_b")

Point = tuple[float, float]


@dataclass(frozen=True)
class RoundPick:
    id: str  # "normal-3": arrangement and pair index
    winner: str | None  # the spawn side that won, or None for a draw
    how: str
    seconds: float
    kills: int


@dataclass(frozen=True)
class BotTrack:
    side: str  # the spawn marker this bot started at
    role: str
    died: int | None  # first frame it is dead in


@dataclass(frozen=True)
class RoundFrames:
    id: str
    winner: str | None
    how: str
    seconds: float
    plans: dict[str, str]  # by spawn side
    times: list[float]  # seconds of each frame
    bots: list[BotTrack]
    frames: list[list[Point]]  # frames[k][bot], metres on the drawing
    shots: list[tuple[int, int, int, bool]]  # frame, shooter bot, target bot, hit
    kills: list[
        tuple[int, int, Point, int | None]
    ]  # frame, bot, where it died, bot that landed the lethal hit


def parse_id(round_id: str, rounds: int) -> tuple[bool, int] | None:
    """(swapped, pair index) of a round id, or None if it is not one of this playtest's rounds."""
    kind, _, number = round_id.partition("-")
    if kind not in ("normal", "swapped") or not number.isascii() or not number.isdigit():
        return None
    index = int(number)
    if str(index) != number or index >= rounds:
        return None
    return kind == "swapped", index


def _play(
    layout: Layout, seed: int, rounds: int, swapped: bool, index: int, record: bool
) -> RoundResult:
    normal_seeds, swapped_seeds = round_seeds(seed, rounds)
    played, other = _kept_arenas(layout, None)  # the arenas the playtest builds
    arena = (other if swapped else played)[index % len(played)]
    return play_round(arena, (swapped_seeds if swapped else normal_seeds)[index], record=record)


def _side(team: str, swapped: bool) -> str:
    return SIDES[(team == "B") != swapped]  # team A starts at spawn_a unless swapped


def _pick(swapped: bool, index: int, result: RoundResult) -> RoundPick:
    winner = None if result.winner is None else _side(result.winner, swapped)
    kind = "swapped" if swapped else "normal"
    return RoundPick(f"{kind}-{index}", winner, result.how, result.t, len(result.kills))


_picks: OrderedDict[tuple[str, int, int], list[RoundPick]] = OrderedDict()
_picks_lock = Lock()
_KEPT_PICKS = 16


def pick_rounds(layout: Layout, seed: int, rounds: int) -> list[RoundPick]:
    """The first rounds of the playtest's seed won by each side, up to PER_SIDE a side, one of
    each side first; fewer where a side wins none of the first SCAN_PAIRS pairs."""
    key = (layout.model_dump_json(), seed, rounds)
    with _picks_lock:
        if key in _picks:
            _picks.move_to_end(key)
            return list(_picks[key])
    found: dict[str, list[RoundPick]] = {side: [] for side in SIDES}
    for index in range(min(rounds, SCAN_PAIRS)):
        for swapped in (False, True):
            pick = _pick(swapped, index, _play(layout, seed, rounds, swapped, index, False))
            if pick.winner and len(found[pick.winner]) < PER_SIDE:
                found[pick.winner].append(pick)
        if all(len(v) == PER_SIDE for v in found.values()):
            break
    picks = [v[i] for i in range(PER_SIDE) for v in found.values() if i < len(v)]
    with _picks_lock:
        _picks[key] = picks
        while len(_picks) > _KEPT_PICKS:
            _picks.popitem(last=False)
    return list(picks)


def _rounded(point: Point) -> Point:
    return round(point[0], POINT_DECIMALS), round(point[1], POINT_DECIMALS)


def _lethal_hits(shots: list[list[tuple[int, int, bool]]], bots: int) -> dict[int, int]:
    """Per bot, the shooter of the hit that took its last HP, from the shots of every tick."""
    hp = [HP] * bots
    lethal: dict[int, int] = {}
    for fired in shots:
        for shooter, target, hit in fired:
            if hit and hp[target] > 0:
                hp[target] -= 1
                if hp[target] == 0:
                    lethal[target] = shooter
    return lethal


def replay(layout: Layout, seed: int, rounds: int, round_id: str) -> RoundFrames | None:
    """The round's frames, or None if `round_id` is not one of the playtest's rounds."""
    parsed = parse_id(round_id, rounds)
    if parsed is None:
        return None
    swapped, index = parsed
    result = _play(layout, seed, rounds, swapped, index, True)
    assert result.frames is not None and result.shots is not None
    ticks = len(result.frames)
    stride = math.ceil(ticks / MAX_FRAMES)
    sampled = sorted({*range(0, ticks, stride), ticks - 1})

    def frame_at(tick: int) -> int:
        """The first sampled frame that shows the state after this tick."""
        return bisect_left(sampled, tick)

    first = result.frames[0]
    died: list[int | None] = [None] * len(first)
    lethal = _lethal_hits(result.shots, len(first))
    kills: list[tuple[int, int, Point, int | None]] = []
    for tick, frame in enumerate(result.frames):
        for bot, (_, pos, alive, _) in enumerate(frame):
            if not alive and died[bot] is None:
                died[bot] = frame_at(tick)
                kills.append((died[bot], bot, _rounded(pos), lethal.get(bot)))
    shots: dict[tuple[int, int, int], bool] = {}
    for tick, fired in enumerate(result.shots):
        for shooter, target, hit in fired:
            key = (frame_at(tick), shooter, target)
            shots[key] = shots.get(key, False) or hit
    winner = None if result.winner is None else _side(result.winner, swapped)
    return RoundFrames(
        id=round_id,
        winner=winner,
        how=result.how,
        seconds=result.t,
        plans={_side(team, swapped): plan for team, plan in result.plans.items()},
        times=[round(t * DT, 2) for t in sampled],
        bots=[
            BotTrack(_side(team, swapped), role, died[i])
            for i, (team, _, _, role) in enumerate(first)
        ],
        frames=[[_rounded(pos) for _, pos, _, _ in result.frames[t]] for t in sampled],
        shots=[(f, s, t, hit) for (f, s, t), hit in sorted(shots.items())],
        kills=kills,
    )
