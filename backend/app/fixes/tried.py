"""The ideas a round tried and why none became a card, in plain words made by code."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.fixes.actions import ActionRefused, FixAction
from app.fixes.cards import label
from app.fixes.config import load_config
from app.fixes.places import Places
from app.fixes.rank import IMPROVE_POINTS, BotRound, improves
from app.layout import Layout

MAX_LISTED: int = load_config()["tried"]["max_listed"]
_RULE = re.compile(r"\brules? \d+ \(([^)]*)\)")


@dataclass(frozen=True)
class Tried:
    idea: str  # the change in plain words, as a card names it
    code: str  # why it made no card, for tests and logs; the screen shows `reason`
    reason: str  # a plain sentence


@dataclass(frozen=True)
class Played:
    """A proposal the bots played, its reason known once the round has ranked and re-tested."""

    number: int
    idea: str


def refused(before: Layout, actions: list[FixAction], error: ActionRefused) -> Tried:
    """An idea validation refused, with the reason in place words and rule names."""
    plain = error.plain or f"the change was refused ({_RULE.sub(r'\1', str(error))})"
    return Tried(label(before, actions), error.code, f"Refused: {Places(before).text(plain)}.")


def reasoned(
    slots: Iterable[Tried | Played], bots: BotRound, cards: set[int], improved: set[int]
) -> list[Tried]:
    """The tries in order, each played proposal given its reason; one on a card is left out.

    `cards`: the proposals a card shows; `improved`: those that still improved on the re-test."""
    out: list[Tried] = []
    for slot in slots:
        if isinstance(slot, Tried):
            out.append(slot)
        elif slot.number not in cards:
            out.append(Tried(slot.idea, *_why(slot.number, bots, improved)))
    return out


def _why(number: int, bots: BotRound, improved: set[int]) -> tuple[str, str]:
    mine = [o for o in bots.options if o.proposal == number]
    if not mine:  # every layout it made was played under an earlier proposal
        return "repeat", "Not tested again: the same change was already tested."
    if number in improved:
        return "left_out", "Left out: another option makes nearly the same change."
    if any(improves(o, bots.current_misses, bots.current_gap) for o in mine):
        if number in bots.retested:
            return "retest_no_better", "Re-tested on fresh games, it was no longer better than now."
        return "outranked", "Not re-tested: other ideas did better or made nearly the same change."
    if min(o.misses for o in mine) > bots.current_misses:
        return "worse", "Tested with the bots: it left the map further from the goal than now."
    points = f"{IMPROVE_POINTS:g}"
    return (
        "no_better",
        f"Tested with the bots: no better than now (no fewer failing rules, under {points} "
        "points fairer).",
    )


def listed(tries: list[Tried], cap: int = MAX_LISTED) -> tuple[list[dict[str, str]], int]:
    """The first `cap` different tries as dicts, and how many more there were."""
    unique = list(dict.fromkeys(tries))
    return [vars(t).copy() for t in unique[:cap]], max(0, len(unique) - cap)
