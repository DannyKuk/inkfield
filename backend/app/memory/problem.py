"""The problem before a fix, made by code from the map and the check and playtest reports."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.agent.playtest_stage import FAIR_BAND
from app.fixes.outcome import goal_misses
from app.fixes.rank import gap as play_gap
from app.layout import Layout, Point
from app.rules.base import RuleContext

EPS = 1e-9
SIDE_TAGS = ("x_nearer_winner", "cover_with_winner", "unfair_other")
COVER_GAP = 2  # covers more near the winner's spawn than near the loser's
BANDS = {0: "fair", 1: "unfair", 2: "far"}


def f(value: float) -> str:
    """A number as it reads in a line: one decimal at most, no trailing zero."""
    return f"{round(value, 1) + 0.0:g}"


def shares(playtest: Mapping[str, Any]) -> dict[str, float | None]:
    return {
        "normal": playtest["normal"]["a_win_rate"],
        "swapped": playtest["swapped"]["a_win_rate"],
        "pooled": playtest["spawn_a_win_rate"],
    }


def is_fair(playtest: Mapping[str, Any]) -> bool:
    lo, hi = FAIR_BAND
    return all(r is not None and lo <= r <= hi for r in shares(playtest).values())


def band(playtest: Mapping[str, Any]) -> str:
    return BANDS[goal_misses(0, playtest)]


def losing_side(playtest: Mapping[str, Any]) -> str | None:
    """ "A" or "B" when the pooled share is outside the fair band, else None."""
    pooled = playtest["spawn_a_win_rate"]
    if pooled is None or FAIR_BAND[0] <= pooled <= FAIR_BAND[1]:
        return None
    return "A" if pooled < 0.5 else "B"


@dataclass(frozen=True)
class Roles:
    """Sides in words: by role when one side lost, else by spawn letter."""

    loser: str | None

    def side(self, letter: str) -> str:
        if self.loser is None:
            return f"spawn {letter}"
        return "the losing side" if letter == self.loser else "the winning side"

    def spawn(self, letter: str) -> str:
        """The spawn of a side, as a place in a line."""
        return f"{self.side(letter)}'s spawn" if self.loser else f"spawn {letter}"


def _centre(points: list[Point]) -> Point:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def cover_counts(layout: Layout) -> dict[str, dict[str, int]]:
    """Covers nearer each spawn, by height, from the centre of the cover's box."""
    counts = {s: {"low": 0, "full": 0} for s in "AB"}
    m = layout.markers
    for cover in layout.covers:
        c = _centre(cover.points)
        letter = "A" if math.dist(c, m.spawn_a) <= math.dist(c, m.spawn_b) else "B"
        counts[letter][cover.height] += 1
    return counts


def walks_to_x(layout: Layout) -> dict[str, float | None]:
    """The shortest walk to X from each spawn."""
    routes = RuleContext(layout).main_routes
    return {n: None if r is None else round(r.length_m, 1) for n, r in routes.items()}


def cause_tags(
    failing: list[int],
    loser: str | None,
    unfair: bool,
    covers: dict[str, dict[str, int]],
    walks: dict[str, float | None],
    x_over: bool,
) -> list[str]:
    """`x_over`: rule 11 fails, the two walks to X differ by more than its limit."""
    tags = [f"rule_{i}" for i in failing]
    if not unfair:
        return tags
    side: list[str] = []
    if loser:
        win = "B" if loser == "A" else "A"
        far, near = walks.get(loser), walks.get(win)
        if x_over and far and near and far > near:
            side.append("x_nearer_winner")
        if sum(covers[win].values()) - sum(covers[loser].values()) >= COVER_GAP:
            side.append("cover_with_winner")
    return tags + (side or ["unfair_other"])


def _count_text(counts: dict[str, int]) -> str:
    parts = [f"{counts[h]} {h}" for h in ("low", "full") if counts[h]]
    return " and ".join(parts) or "none"


def _x_text(walks: dict[str, float | None], x_over: bool, roles: Roles) -> str:
    """X by side as a relation a grid cell can't flip: rule 11's result, not the metres."""
    a, b = walks.get("A"), walks.get("B")
    if a is None or b is None:
        return "X is not reachable from both spawns"
    if not x_over or a == b:
        return "X is about as near for both " + ("sides" if roles.loser else "spawns")
    nearer = "B" if a > b else "A"
    return f"X is nearer {roles.side(nearer)}"


def _rule_text(rule: Mapping[str, Any]) -> str:
    if rule["value"] is None or rule["threshold"] is None:
        return f"rule {rule['id']}"
    unit = f" {rule['unit']}" if rule["unit"] else ""
    return f"rule {rule['id']} ({f(rule['value'])}{unit} against {f(rule['threshold'])}{unit})"


def _play_text(play: Mapping[str, Any], roles: Roles, how: str) -> str:
    pooled = play["pooled"]
    if pooled is None:
        return "no round was decided"
    if how == "fair":
        return f"the play is fair (spawn A won {f(pooled * 100)}%)"
    if roles.loser:
        won = pooled if roles.loser == "A" else 1 - pooled
        return f"the losing side won {f(won * 100)}% ({how})"
    return (
        f"the play is {how} (spawn A won {f(pooled * 100)}%, as laid out "
        f"{f(play['normal'] * 100)}%, sides swapped {f(play['swapped'] * 100)}%)"
    )


def problem_of(
    layout: Layout, check: Mapping[str, Any], playtest: Mapping[str, Any], round_no: int
) -> dict[str, Any]:
    """The numbers of the map before the fix and the one line made from them."""
    rules = [
        {k: r[k] for k in ("id", "kind", "value", "threshold", "unit")}
        for r in check["rules"]
        if not r["passed"]
    ]
    musts = [r for r in rules if r["kind"] == "must"]
    play = shares(playtest)
    how = band(playtest)
    loser = losing_side(playtest)
    covers = cover_counts(layout)
    walks = walks_to_x(layout)
    rule_11 = next((r for r in check["rules"] if r["id"] == 11), None)
    x_over = rule_11 is not None and rule_11["value"] is not None and not rule_11["passed"]
    tags = cause_tags([r["id"] for r in musts], loser, how != "fair", covers, walks, x_over)
    roles = Roles(loser)
    width, depth = layout.size_m
    order = ("B", "A") if loser == "B" else ("A", "B")  # the loser first, so mirrors read alike
    cover = ", ".join(f"{roles.side(s)} {_count_text(covers[s])}" for s in order)
    rule_text = "must rules failed: " + ", ".join(_rule_text(r) for r in musts) if musts else None
    text = (
        f"Round {round_no}, {f(width)} x {f(depth)} m: {_play_text(play, roles, how)}; "
        f"cover by side: {cover}; {_x_text(walks, x_over, roles)}; "
        f"{rule_text or 'no must rule failed'}."
    )
    return {
        "rules": rules,
        "shares": play,
        "gap": round(play_gap(playtest), 6),
        "band": how,
        "losing_side": loser,
        "cover": covers,
        "walk_to_x_m": walks,
        "tags": tags,
        "text": text,
    }
