"""The ideas a round tried and why none became a card, in plain words made by code."""

from collections.abc import Iterable
from dataclasses import dataclass

from app.fixes.actions import ActionRefused, FixAction
from app.fixes.answer import Dropped
from app.fixes.cards import label
from app.fixes.config import load_config
from app.fixes.places import Places
from app.fixes.rank import IMPROVE_POINTS, BotRound, improves
from app.fixes.suggestion import AIM_RULE, TIERS
from app.layout import Layout

MAX_LISTED: int = load_config()["tried"]["max_listed"]
_OTHER = "it isn't a change this round can make"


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
    plain = Places(before).text(error.plain or _OTHER)
    return Tried(label(before, actions), error.code, f"Refused: {plain}.")


def dropped(before: Layout, got: Dropped) -> Tried:
    """An idea the answer's check dropped, in plain words."""
    plain = Places(before).text(got.plain or _OTHER)
    return Tried(label(before, got.actions), got.code, f"Refused: {plain}.")


def reasoned(
    before: Layout,
    slots: Iterable[Tried | Played],
    bots: BotRound,
    cards: set[int],
    improved: set[int],
) -> list[Tried]:
    """The tries in order, each played proposal given its reason; one on a card is left out.

    `cards`: the proposals a card shows; `improved`: those that still improved on the re-test."""
    slots = list(slots)
    listed_nos = {s.number for s in slots if isinstance(s, Played)} - cards
    out: list[Tried] = []
    for slot in slots:
        if isinstance(slot, Tried):
            out.append(slot)
        elif slot.number not in cards:
            if not any(o.proposal == slot.number for o in bots.options):
                # The same change was played under an earlier proposal, which says why.
                if bots.repeat_of.get(slot.number) in cards | listed_nos:
                    continue
            out.append(Tried(_played(before, slot, bots), *_why(slot.number, bots, improved)))
    return out


def _played(before: Layout, slot: Played, bots: BotRound) -> str:
    """The idea as the bots played it: a snapped proposal as its card would say it."""
    moved = [o for o in bots.options if o.proposal == slot.number and o.snapped]
    if not moved:
        return slot.idea
    first = min(moved, key=lambda o: o.version)
    return f"{label(before, first.actions)} ({Places(before).text(first.snapped or '')})"


def _why(number: int, bots: BotRound, improved: set[int]) -> tuple[str, str]:
    mine = [o for o in bots.options if o.proposal == number]
    if not mine:  # every layout it made was played under an earlier proposal
        return "repeat", "Not tested again: the same change was already tested."
    if number in improved:
        return "left_out", "Left out: another option makes nearly the same change."
    passed = (  # an extra round's keep rule stands in for "improves"
        any(bots.tier(o) < TIERS[None] for o in mine)
        if bots.aim
        else any(improves(o, bots.current_misses, bots.current_gap) for o in mine)
    )
    if passed:
        if number in bots.retested:
            return "retest_no_better", "Re-tested on fresh games, it was no longer better than now."
        return "outranked", "Not re-tested: other ideas did better or made nearly the same change."
    if bots.aim:
        return "misses_aim", (
            f"Tested with the bots: it didn't fix rule {AIM_RULE} or make it clearly better "
            "while keeping every must rule and a fair play."
        )
    if min(o.misses for o in mine) > bots.current_misses:
        return "worse", "Tested with the bots: it left the map further from the goal than now."
    points = f"{IMPROVE_POINTS:g}"
    return (
        "no_better",
        f"Tested with the bots: no better than now (no fewer failing rules, under {points} "
        "points fairer).",
    )


def listed(tries: list[Tried], cap: int = MAX_LISTED) -> tuple[list[dict[str, str]], int]:
    """The first `cap` tries as dicts, one for each idea (the first reason stands), and how many
    ideas came after."""
    unique: dict[str, Tried] = {}
    for t in tries:
        unique.setdefault(t.idea, t)
    return [vars(t).copy() for t in list(unique.values())[:cap]], max(0, len(unique) - cap)
