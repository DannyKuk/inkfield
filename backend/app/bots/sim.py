"""One round of 5v5 bots playing a layout, from a seed: capture the objective or eliminate."""

import math
import random
from bisect import bisect_right
from dataclasses import dataclass, field

from app.bots.arena import Arena, Lane, Point

DT = 0.25  # s per tick
SPEED = 5.0  # m/s
HP = 4
TIME_LIMIT_S = 90.0
SIGHT_RANGE_M = 50.0
CAPTURE_RADIUS_M = 4.0
CAPTURE_TIME_S = 8.0
HIT_NEAR = 0.7  # hit chance per tick at point blank
HIT_FALLOFF_M = 9.0  # it falls by e every this many metres
HIT_FLOOR = 0.06
ROLES = {
    "default": ["rush", "rush", "support", "flank", "anchor"],
    "rush": ["rush", "rush", "rush", "support", "flank"],
    "split": ["rush", "support", "flank", "flank", "anchor"],
}
LANE_OF = {"rush": 0, "support": 1, "flank": 2, "anchor": "hold"}
_STEP = SPEED * DT
_SPREAD = 1.15 - 0.85  # as `uniform(0.85, 1.15)` computes it: a + (b - a) * random()


@dataclass(frozen=True)
class Kill:
    t: float
    victim: str  # team that lost the bot
    pos: Point  # metres, on the drawing
    role: str


@dataclass
class RoundResult:
    winner: str | None  # "A", "B" or None for a draw
    how: str  # "elimination", "capture" or "timeout"
    t: float
    first_contact: float | None
    kills: list[Kill]
    plans: dict[str, str]
    frames: list[list[tuple[str, Point, bool, str]]] | None = field(default=None, repr=False)
    shots: list[list[tuple[int, int, bool]]] | None = field(default=None, repr=False)  # per tick

    @property
    def ticks(self) -> int:
        """Ticks played: a round ends in the tick that starts at t; a timeout plays them all."""
        return round(self.t / DT) + (self.how != "timeout")


class Bot:
    __slots__ = (
        "id",
        "team",
        "role",
        "lane",
        "along",
        "i",
        "cell",
        "pos",
        "hp",
        "seen",
        "react",
        "moving",
        "phase",
    )

    def __init__(self, i: int, team: str, role: str, lane: Lane):
        self.id, self.team, self.role = i, team, role
        self.set_lane(lane)
        self.hp, self.seen, self.react, self.moving, self.phase = HP, {}, {}, True, "go"

    @property
    def at_end(self) -> bool:
        return self.i >= len(self.lane.cells) - 1

    def set_lane(self, lane: Lane) -> None:
        self.lane, self.along, self.i = lane, 0.0, 0  # metres walked on the lane, and the cell
        self.cell, self.pos = lane.cells[0], lane.xy[0]

    def advance(self, metres: float) -> None:
        lane = self.lane
        self.along = min(lane.along_m[-1], self.along + metres)
        i = self.i = bisect_right(lane.along_m, self.along) - 1
        self.cell, self.pos = lane.cells[i], lane.xy[i]


def hit_chance(arena: Arena, shooter: Bot, target: Bot, d_m: float) -> float:
    p = max(HIT_FLOOR, HIT_NEAR * math.exp(-d_m / HIT_FALLOFF_M))
    if arena.in_cover(target.cell, shooter.cell):
        p *= 0.55
    if shooter.moving:
        p *= 0.6
    if target.moving:
        p *= 0.85
    return p


def play_round(arena: Arena, seed: int, record: bool = False) -> RoundResult:
    rng = random.Random(seed)
    bots: list[Bot] = []
    plans: dict[str, str] = {}
    flanks = flank_lanes(arena, seed)
    supports = support_lanes(arena, flanks)
    for team in "AB":
        plans[team] = rng.choice(list(ROLES))
        for role in ROLES[plans[team]]:
            if role == "flank":
                lane = flanks[team]
            elif role == "support":
                lane = supports[team]
            else:
                lane = arena.lanes[team][LANE_OF[role]]
            bots.append(Bot(len(bots), team, role, lane))
            bots[-1].advance(rng.randint(0, 3) * arena.grid.cell_m)  # small spawn spread
    kills: list[Kill] = []
    frames: list = []
    shots: list = []
    fired: list[tuple[int, int, bool]] = []
    hold = {"A": 0.0, "B": 0.0}
    t = 0.0
    first_contact = None
    winner, how = None, "timeout"
    los, seen_cells, rnd = arena.los, arena.seen_cells, rng.random
    while t < TIME_LIMIT_S:
        alive = [b for b in bots if b.hp > 0]
        # --- perception and shooting (simultaneous) ---
        dmg: list[Bot] = []
        engaged: set[int] = set()
        seen_by: dict[int, list[tuple[float, Bot]]] = {b.id: [] for b in alive}
        team_b = [e for e in alive if e.team == "B"]
        for a in alive:
            if a.team != "A":
                continue
            a_pos, a_cell, a_seen = a.pos, a.cell, seen_by[a.id]
            for e in team_b:  # each pair once: sight and distance are symmetric
                d = math.dist(a_pos, e.pos)
                if d < SIGHT_RANGE_M:
                    e_cell = e.cell
                    key = (a_cell, e_cell) if a_cell <= e_cell else (e_cell, a_cell)
                    seen = seen_cells.get(key)
                    if seen is None:
                        seen = los(a_cell, e_cell)
                    if seen:
                        a_seen.append((d, e))
                        seen_by[e.id].append((d, a))
        for b in alive:
            vis = seen_by[b.id]
            if not vis:
                if b.seen:
                    b.seen.clear()
                continue
            engaged.add(b.id)
            if first_contact is None:
                first_contact = t
            d, e = min(vis, key=_first) if len(vis) > 1 else vis[0]
            if e.id not in b.react:
                b.react[e.id] = max(0.1, rng.gauss(0.35, 0.1)) + (0.25 if b.moving else 0.0)
            b.seen[e.id] = b.seen.get(e.id, 0.0) + DT
            if b.seen[e.id] >= b.react[e.id]:
                hit = rng.random() < hit_chance(arena, b, e, d)
                if record:
                    fired.append((b.id, e.id, hit))
                if hit:
                    dmg.append(e)
        if dmg:
            kills += [Kill(t, e.team, arena.drawn(e.pos), e.role) for e in take_hits(dmg)]
            alive = [b for b in bots if b.hp > 0]
        # --- movement ---
        for b in alive:
            if b.id in engaged:
                b.moving = False
                continue
            if b.role == "anchor" and b.phase == "go" and b.at_end:
                b.phase = "hold"
            if b.phase == "hold":
                if retake(arena, b, alive, hold):
                    b.set_lane(arena.lanes[b.team]["hold_to_x"])
                    b.phase = "push"
                else:
                    b.moving = False
                    continue
            # `advance` by `SPEED * DT * rng.uniform(0.85, 1.15)`, written out: it runs most
            lane, before = b.lane, b.i
            b.along = min(lane.along_m[-1], b.along + _STEP * (0.85 + _SPREAD * rnd()))
            i = bisect_right(lane.along_m, b.along) - 1
            if i != before:
                b.i, b.cell, b.pos = i, lane.cells[i], lane.xy[i]
                b.moving = True
            else:
                b.moving = False
        if record:
            frames.append([(b.team, arena.drawn(b.pos), b.hp > 0, b.role) for b in bots])
            shots.append(fired)
            fired = []
        ended = settle(arena, bots, hold)
        if ended:
            winner, how = ended
            break
        t += DT
    return RoundResult(
        winner,
        how,
        round(t, 2),
        first_contact,
        kills,
        plans,
        frames if record else None,
        shots if record else None,
    )


def flank_lanes(arena: Arena, seed: int) -> dict[str, Lane]:
    """Each team's flank lane this round: one draw per team from its own generator, so a team
    without a second route plays the round's own dice as before."""
    lanes = {team: arena.lanes[team][2] for team in "AB"}
    if arena.flank_mix["A"] is None and arena.flank_mix["B"] is None:
        return lanes
    draw = random.Random(seed + 1)
    for team in "AB":
        u, mix = draw.random(), arena.flank_mix[team]
        if mix is not None and u < mix.share:
            lanes[team] = mix.alt
    return lanes


def support_lanes(arena: Arena, flanks: dict[str, Lane]) -> dict[str, Lane]:
    """Support walks the flankers' route when it is a different way to X than rush's lane, else
    its own careful lane."""
    out = {}
    for team in "AB":
        today, alt = arena.flank_apart[team]
        mix = arena.flank_mix[team]
        apart = alt if mix is not None and flanks[team] is mix.alt else today
        out[team] = flanks[team] if apart else arena.lanes[team][LANE_OF["support"]]
    return out


def _first(seen: tuple[float, Bot]) -> float:
    return seen[0]


def take_hits(hits: list[Bot]) -> list[Bot]:
    """Each hit takes one HP (a bot hit twice in a tick loses two); the bots that died now."""
    for bot in hits:
        bot.hp -= 1
    return [bot for bot in {b.id: b for b in hits}.values() if bot.hp <= 0]


def retake(arena: Arena, anchor: Bot, alive: list[Bot], hold: dict[str, float]) -> bool:
    """Does a holding anchor leave for X: its team's last bot, or X lost half way to a capture?"""
    mates = [o for o in alive if o.team == anchor.team]
    if len(mates) == 1:
        return True
    enemy = "B" if anchor.team == "A" else "A"
    return hold[enemy] >= CAPTURE_TIME_S / 2 and not any(on_x(arena, o) for o in mates)


def on_x(arena: Arena, bot: Bot) -> bool:
    """A live bot strictly within the capture radius of X's cell centre and seeing it."""
    return bot.hp > 0 and _near_x(arena, bot)


def _near_x(arena: Arena, bot: Bot) -> bool:
    """`on_x` but for being alive; a bot's point is its cell's centre, so it goes by cell."""
    near = arena.near_x.get(bot.cell)
    if near is None:
        near = arena.near_x[bot.cell] = math.dist(
            bot.pos, arena.x_xy
        ) < CAPTURE_RADIUS_M and arena.los(bot.cell, arena.x_index)
    return near


def settle(arena: Arena, bots: list[Bot], hold: dict[str, float]) -> tuple[str | None, str] | None:
    """End of a tick, after shots and moves: elimination first, then the hold clocks and capture."""
    near = {"A": False, "B": False}
    left = {"A": False, "B": False}
    for b in bots:
        if b.hp > 0:
            left[b.team] = True
            if not near[b.team] and _near_x(arena, b):
                near[b.team] = True
    if not left["A"] or not left["B"]:
        return ("A" if left["A"] else ("B" if left["B"] else None)), "elimination"
    for k, o in (("A", "B"), ("B", "A")):
        if not near[k]:
            hold[k] = 0.0  # holding means staying
        elif not near[o]:
            hold[k] += DT  # a contest pauses both clocks
    for k in "AB":
        if hold[k] >= CAPTURE_TIME_S:
            return k, "capture"
    return None
