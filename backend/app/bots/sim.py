"""One round of bots playing a layout, from a seed.

Port of the spike's `play_round`. Game mode (fixed): 5v5, both teams spawn, objective X. A team
wins by holding X (an alive member within 4 m, no enemy within 4 m) for 8 s in total, or by
eliminating the other team. 90 s limit, then a draw. Roles: rush, support, flank, anchor (holds
an angle near X). Each round each team picks a plan (default / rush / split). Fights: who sees
first, reaction time, holding vs moving, distance and low cover change the odds.

`play_round(arena, seed)` is deterministic: the same arena and seed give the same `RoundResult`.
Nothing else is random (the arena itself is deterministic).
"""

import math
import random
from bisect import bisect_right
from dataclasses import dataclass, field

from app.bots.arena import Arena, Lane, Point

DT = 0.25  # s per tick
SPEED = 5.0  # m/s
HP = 3
TIME_LIMIT_S = 90.0
SIGHT_RANGE_M = 50.0
CAPTURE_RADIUS_M = 4.0
CAPTURE_TIME_S = 8.0
CONTEST_RADIUS_M = 6.0
ROLES = {
    "default": ["rush", "rush", "support", "flank", "anchor"],
    "rush": ["rush", "rush", "rush", "support", "flank"],
    "split": ["rush", "support", "flank", "flank", "anchor"],
}
LANE_OF = {"rush": 0, "support": 1, "flank": 2, "anchor": "hold"}


@dataclass(frozen=True)
class Kill:
    t: float
    victim: str  # team that lost the bot
    pos: Point  # metres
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


class Bot:
    __slots__ = (
        "id",
        "team",
        "role",
        "lane",
        "along",
        "i",
        "hp",
        "seen",
        "react",
        "moving",
        "phase",
    )

    def __init__(self, i: int, team: str, role: str, lane: Lane):
        self.id, self.team, self.role, self.lane = i, team, role, lane
        self.along, self.i = 0.0, 0  # metres walked on the lane, and the cell that is
        self.hp, self.seen, self.react, self.moving, self.phase = HP, {}, {}, True, "go"

    @property
    def cell(self) -> int:
        return self.lane.cells[self.i]

    @property
    def pos(self) -> Point:
        return self.lane.xy[self.i]

    @property
    def at_end(self) -> bool:
        return self.i >= len(self.lane.cells) - 1

    def set_lane(self, lane: Lane) -> None:
        self.lane, self.along, self.i = lane, 0.0, 0

    def advance(self, metres: float) -> None:
        self.along = min(self.lane.length_m, self.along + metres)
        self.i = bisect_right(self.lane.along_m, self.along) - 1


def hit_chance(arena: Arena, shooter: Bot, target: Bot, d_m: float) -> float:
    p = max(0.12, 0.7 - d_m / 70)
    if arena.cover.flat[target.cell]:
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
    for team in "AB":
        plans[team] = rng.choice(list(ROLES))
        for role in ROLES[plans[team]]:
            bots.append(Bot(len(bots), team, role, arena.lanes[team][LANE_OF[role]]))
            bots[-1].advance(rng.randint(0, 3) * arena.grid.cell_m)  # small spawn spread
    kills: list[Kill] = []
    frames: list = []
    hold = {"A": 0.0, "B": 0.0}
    t = 0.0
    first_contact = None
    winner, how = None, "timeout"
    x = arena.x_xy
    while t < TIME_LIMIT_S:
        alive = [b for b in bots if b.hp > 0]
        # --- perception and shooting (simultaneous) ---
        dmg: list[Bot] = []
        engaged: set[int] = set()
        for b in alive:
            vis = []
            for e in alive:
                if e.team == b.team:
                    continue
                d = math.dist(b.pos, e.pos)
                if d < SIGHT_RANGE_M and arena.los(b.cell, e.cell):
                    vis.append((d, e))
            if not vis:
                b.seen.clear()
                continue
            engaged.add(b.id)
            if first_contact is None:
                first_contact = t
            d, e = min(vis, key=lambda v: v[0])
            if e.id not in b.react:
                b.react[e.id] = max(0.1, rng.gauss(0.35, 0.1)) + (0.25 if b.moving else 0.0)
            b.seen[e.id] = b.seen.get(e.id, 0.0) + DT
            if b.seen[e.id] >= b.react[e.id] and rng.random() < hit_chance(arena, b, e, d):
                dmg.append(e)
        for e in dmg:
            e.hp -= 1
        for e in {e.id: e for e in dmg}.values():
            if e.hp <= 0:
                kills.append(Kill(t, e.team, e.pos, e.role))
        # --- movement ---
        alive = [b for b in bots if b.hp > 0]
        contested = any(math.dist(b.pos, x) < CONTEST_RADIUS_M for b in alive)
        for b in alive:
            if b.id in engaged:
                b.moving = False
                continue
            if b.role == "anchor" and b.phase == "go" and b.at_end:
                b.phase = "hold"
            if b.phase == "hold":
                mates = sum(1 for o in alive if o.team == b.team)
                if t > 45 or mates <= 2 or (contested and t > 20):
                    b.set_lane(arena.lanes[b.team]["hold_to_x"])
                    b.phase = "push"
                else:
                    b.moving = False
                    continue
            before = b.i
            b.advance(SPEED * DT * rng.uniform(0.85, 1.15))
            b.moving = b.i != before
        if record:
            frames.append([(b.team, b.pos, b.hp > 0, b.role) for b in bots])
        # --- objective / elimination ---
        alive_team = {k: [b for b in bots if b.hp > 0 and b.team == k] for k in "AB"}
        if not alive_team["A"] or not alive_team["B"]:
            winner = "A" if alive_team["A"] else ("B" if alive_team["B"] else None)
            how = "elimination"
            break
        near = {k: any(math.dist(b.pos, x) < CAPTURE_RADIUS_M for b in alive_team[k]) for k in "AB"}
        for k, o in (("A", "B"), ("B", "A")):
            if near[k] and not near[o]:
                hold[k] += DT
        if hold["A"] >= CAPTURE_TIME_S or hold["B"] >= CAPTURE_TIME_S:
            winner, how = ("A" if hold["A"] >= CAPTURE_TIME_S else "B"), "capture"
            break
        t += DT
    return RoundResult(
        winner, how, round(t, 2), first_contact, kills, plans, frames if record else None
    )
