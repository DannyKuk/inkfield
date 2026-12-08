"""Round outcome: is the goal met, what still fails, which round is next, and the UI message."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace
from typing import Any

from app.agent.playtest_stage import FAIR_BAND, is_borderline, is_fair
from app.bots import PlaytestResult
from app.fixes.actions import EXTRA_ROUNDS
from app.fixes.config import load_config
from app.rules.base import RuleResult

FAR_POINTS: float = load_config()["fairness"]["far_points"]
_EPS = 1e-9  # a share of 0.65 is 15 points from 0.5, not 15.000000000000002
LAST_ROUND = 4
COVER_ROUND = 3  # the round that adds cover
FAIRNESS_RULE_ID = 12  # the goal's fairness part, named like a rule in the UI
FAIRNESS_RULE_NAME = "Bots say fair"  # its name there
REASONS_CAP = 2  # failing rules that get their own reason, so the line stays short
# round -> (what it changes, what it may do, change cost): the one place for the wording
ROUNDS = {
    1: ("the spawns", "move a spawn"),
    2: ("the objective", "move X"),
    3: ("cover", "add, shrink or move cover"),
    4: ("the structure", "add, shorten or remove walls, open a gap or remove cover"),
}
ROUNDS |= dict.fromkeys(
    EXTRA_ROUNDS,
    (
        "cover and the structure",
        "add, shrink or move cover; add, shorten or remove walls, open a gap or remove cover",
    ),
)
TRIED = {1: "Moving spawns", 2: "Moving spawns and X", 3: "Changing spawns, X and cover"}


@dataclass(frozen=True)
class FailingRule:
    id: int
    name: str
    value: float | None
    threshold: float | None
    unit: str
    explanation: str


@dataclass(frozen=True)
class FairShare:
    label: str
    rate: float | None


@dataclass(frozen=True)
class Outcome:
    goal_met: bool
    failing_rules: list[FailingRule] = field(default_factory=list)
    unfair: list[FairShare] = field(default_factory=list)  # the win shares outside the band
    next_round: int | None = None  # None: goal met, or the rounds are used up
    message: str = ""
    summary: str = ""  # the same line without the numbers in brackets
    borderline: bool = False  # the play fails the goal, but another playtest could pass it

    @property
    def failing_ids(self) -> list[int]:
        return [r.id for r in self.failing_rules] + ([FAIRNESS_RULE_ID] if self.unfair else [])


def _in_band(s: FairShare) -> bool:
    return s.rate is not None and FAIR_BAND[0] <= s.rate <= FAIR_BAND[1]


def _is_far(rate: float | None) -> bool:
    return rate is None or abs(rate - 0.5) * 100 > FAR_POINTS + _EPS


def _half_up(value: float, digits: int) -> str:
    """The exact float rounded half up, as the screen's toFixed does."""
    return str(Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _percent(rate: float) -> str:
    """One decimal; more digits only until the number shown is outside the fair band too."""
    lo, hi = FAIR_BAND
    if lo <= rate <= hi:
        return f"{_half_up(rate * 100, 1)}%"
    for digits in range(1, 7):
        text = _half_up(rate * 100, digits)
        if not lo <= float(text) / 100 <= hi:
            return f"{text}%"
    return f"{(math.floor(rate * 1e8) if rate < lo else math.ceil(rate * 1e8)) / 1e6:.6f}%"


def _first_sentence(text: str) -> str:
    return text.split(". ")[0].rstrip(".")


def _rule_text(r: FailingRule, with_reason: bool) -> str:
    detail = _first_sentence(r.explanation) if with_reason and r.explanation else r.name
    return f"rule {r.id} still fails ({detail})"


def _bots_text(unfair: list[FairShare], borderline: bool = False) -> str:
    furthest = max(unfair, key=lambda s: 1.0 if s.rate is None else abs(s.rate - 0.5))
    worst = next((s for s in unfair if s.label == "pooled"), furthest)
    lo, hi = (round(b * 100) for b in FAIR_BAND)
    if worst.rate is None:
        detail = f"no round was decided {worst.label}"
    elif worst.label == "pooled":
        side, share = ("A", worst.rate) if worst.rate > 0.5 else ("B", 1 - worst.rate)
        detail = f"leans {side}, {_percent(share)} over both arrangements, fair is {lo}-{hi}%"
    else:
        detail = f"team A wins {_percent(worst.rate)} {worst.label}, fair is {lo}-{hi}%"
    how = (
        "far from fair"
        if _is_far(worst.rate)
        else "unfair, but borderline"
        if borderline
        else "unfair"
    )
    return f"rule {FAIRNESS_RULE_ID} still fails (the bots find it {how}: {detail})"


def _failing_text(
    rules: list[FailingRule], unfair: list[FairShare], borderline: bool = False, nxt: int = 0
) -> str:
    # round 3 can fill a narrow passage with cover, so rule 9 keeps its sentence there
    parts = [
        _rule_text(r, i < REASONS_CAP or (r.id == 9 and nxt == COVER_ROUND))
        for i, r in enumerate(rules)
    ]
    if unfair:
        parts.append(_bots_text(unfair, borderline))
    return "; ".join(parts)


def _short_failing(
    rules: list[FailingRule], unfair: list[FairShare], borderline: bool = False
) -> str:
    ids = [str(r.id) for r in rules] + (
        [f"{FAIRNESS_RULE_ID} (borderline)" if borderline else str(FAIRNESS_RULE_ID)]
        if unfair
        else []
    )
    if len(ids) == 1:
        return f"rule {ids[0]} still fails"
    return f"rules {', '.join(ids[:-1])} and {ids[-1]} still fail"


def _message(
    done: int,
    rules: list[FailingRule],
    unfair: list[FairShare],
    borderline: bool = False,
    short: bool = False,
) -> str:
    if short:
        what = _short_failing(rules, unfair, borderline)
    else:
        what = _failing_text(rules, unfair, borderline, done + 1)
    if done >= LAST_ROUND:
        return f"No more rounds: {what}. The scene is built from this map."
    nxt = done + 1
    area, may = ROUNDS[nxt]
    head = (
        f"The map misses the goal: {what}."
        if done == 0
        else f"{TRIED[done]} wasn't enough: {what}."
    )
    return f"{head} Round {nxt} may change {area}: {may}."


def _shares(playtest: PlaytestResult | Mapping[str, Any]) -> PlaytestResult:
    """A playtest report as the graph state keeps it, read like a result (shares and ranges)."""
    if not isinstance(playtest, Mapping):
        return playtest

    def side(report: Mapping[str, Any]) -> SimpleNamespace:
        return SimpleNamespace(a_win_rate=report["a_win_rate"], a_win_ci95=report.get("a_win_ci95"))

    return SimpleNamespace(  # type: ignore[return-value]
        rounds=playtest.get("rounds"),
        normal=side(playtest["normal"]),
        swapped=side(playtest["swapped"]),
        spawn_a_win_rate=playtest["spawn_a_win_rate"],
        spawn_a_likely=playtest.get("spawn_a_likely"),
    )


def goal_misses(failing_musts: int, playtest: PlaytestResult | Mapping[str, Any]) -> int:
    """How far from the goal: the failing must rules, plus rule 12 once for an unfair play and
    twice for one more than `FAR_POINTS` from 50%."""
    shares = _shares(playtest)
    if is_fair(shares):
        return failing_musts
    rates = (shares.normal.a_win_rate, shares.swapped.a_win_rate, shares.spawn_a_win_rate)
    return failing_musts + (2 if any(_is_far(r) for r in rates) else 1)


def goal_is_met(failing_musts: int, playtest: PlaytestResult | Mapping[str, Any]) -> bool:
    """The one goal check: no failing must rule and a fair playtest."""
    return goal_misses(failing_musts, playtest) == 0


def round_outcome(
    check: list[RuleResult], playtest: PlaytestResult, rounds_done: int = 0
) -> Outcome:
    """The goal is met when the playtest is fair and every must rule passes.

    `rounds_done` is 0 after the first check and playtest, then the last round that ran."""
    failing = [
        FailingRule(r.id, r.name, r.value, r.threshold, r.unit, r.explanation)
        for r in check
        if r.kind == "must" and not r.passed
    ]
    shares = [
        FairShare("as laid out", playtest.normal.a_win_rate),
        FairShare("with sides swapped", playtest.swapped.a_win_rate),
        FairShare("pooled", playtest.spawn_a_win_rate),
    ]
    met = goal_is_met(len(failing), playtest)
    unfair = [] if met or is_fair(playtest) else [s for s in shares if not _in_band(s)]
    if met:
        said = "The map is fair and every must rule passes."
        return Outcome(True, message=said, summary=said)
    nxt = rounds_done + 1 if rounds_done < LAST_ROUND else None
    borderline = bool(unfair) and is_borderline(playtest)
    message = _message(rounds_done, failing, unfair, borderline)
    summary = _message(rounds_done, failing, unfair, borderline, short=True)
    return Outcome(False, failing, unfair, nxt, message, summary, borderline)


def outcome_from_rules(
    rules: list[RuleResult], playtest_report: Mapping[str, Any], rounds_done: int = 0
) -> Outcome:
    """`round_outcome` of check results and a playtest report as the graph state keeps it."""
    return round_outcome(rules, _shares(playtest_report), rounds_done)


def outcome_of(
    check_report: Mapping[str, Any], playtest_report: Mapping[str, Any], rounds_done: int = 0
) -> Outcome:
    """`round_outcome` of the check and playtest stages' reports as the graph state keeps them."""
    rules = [RuleResult(**r) for r in check_report["rules"]]
    return outcome_from_rules(rules, playtest_report, rounds_done)
