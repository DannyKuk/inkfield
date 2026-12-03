"""A card's reason never claims or denies a fix its measured option disagrees with, and names
covers and walls by place."""

import json
import random
import re
from pathlib import Path
from typing import Any

import pytest

from app.bots.playtest import KillZones, PlaytestResult, SideResult, wilson
from app.fixes.actions import parse_actions
from app.fixes.answer import known_rule_ids
from app.fixes.card_text import checked
from app.fixes.cards import card
from app.fixes.places import Places
from app.fixes.rank import Option
from app.layout import Layout
from app.rules.base import RuleResult

KNOWN = known_rule_ids()
FIXTURES = Path(__file__).parent / "fixtures"


def check(reason: str, fixed: set[int]) -> str:
    return checked(reason, KNOWN, fixed)


# (reason, fixed, what the card shows): the decision's table
CASES = [
    (
        "Add low cover near X to address its lack of cover (rule 4).",
        {4},
        "Add low cover near X to address its lack of cover (rule 4).",
    ),
    ("Add low cover near X to address its lack of cover (rule 4).", set(), ""),
    ("Add cover at X and mirror cover on B's side to address rules 4, 7 and 12.", {4, 12}, ""),
    (  # the walkthrough's card 2, under a "Fixes 12" chip
        "Moving X closer to B, but objective movement alone is unlikely to correct rule 12.",
        {12},
        "Moving X closer to B.",
    ),
    ("Objective movement alone is unlikely to correct rule 12.", set(), ""),
    (  # the walkthrough's rule 11, which no card fixed
        "A small move toward the midpoint should reduce the travel-time gap (rule 11).",
        set(),
        "",
    ),
    ("This fixes rule 3.", set(), ""),
    (
        "A small move tests a spawn; it preserves rules 3, 5, and 11.",
        set(),
        "A small move tests a spawn.",
    ),
    ("This does not break rule 3 and fixes rule 4.", {4}, ""),
    ("It doesn't move the spawns and fixes rule 4.", {4}, ""),
    ("It remains a small change that fixes rule 7.", {7}, ""),
    ("It cannot hurt rule 3 and should produce a fair playtest.", {3, 12}, ""),
    ("This move produced a fair playtest.", set(), ""),
    ("This move produced a fair playtest.", {12}, "This move produced a fair playtest."),
    (
        "Move B slightly toward the middle to reduce A's win advantage.",
        {12},
        "Move B slightly toward the middle to reduce A's win advantage.",
    ),
    ("Move B slightly toward the middle to reduce A's win advantage.", set(), ""),
    ("A wall alone should fix rule 8.", {8}, ""),
    (
        "Adds cover near X, addressing rules 4 and 7; rule 8 remains unresolved.",
        {4, 7},
        "Adds cover near X, addressing rules 4 and 7.",
    ),
    (
        "A small move toward X helps B; it cannot replace the missing mirrored cover.",
        {4},
        "A small move toward X helps B; it cannot replace the missing mirrored cover.",
    ),
    (
        "Moves B to (10, 8) to shorten the walk to X.",
        set(),
        "Moves B to (10, 8) to shorten the walk to X.",
    ),
    (
        "Moves X 2 m toward (48, 16.8) for rule 7.",
        {7},
        "Moves X 2 m toward (48, 16.8) for rule 7.",
    ),
    ("Aims at rule 2 (Spawns can't see each other)", {2}, ""),
    (
        "A slight shift keeps timing similar (11), but cannot add X cover (4, 12).",
        {11},
        "A slight shift keeps timing similar (11).",
    ),
    (
        "Rule 11: moving B a little north is a small adjustment.",
        {11},
        "Rule 11: moving B a little north is a small adjustment.",
    ),
    (
        "A small move of B toward X may reduce the timing gap (rule 11), but will not correct "
        "the cover imbalance (rule 12).",
        set(),
        "",
    ),
]


@pytest.mark.parametrize(("reason", "fixed", "shown"), CASES)
def test_each_case_of_the_decision_table(reason, fixed, shown):
    assert check(reason, fixed) == shown


def recorded_reasons() -> list[str]:
    """Every reason the agent gave in the recorded fixtures."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "reason" and isinstance(item, str):
                    found.add(item)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and value.lstrip().startswith(("{", "[")):
            try:
                walk(json.loads(value))
            except ValueError:
                pass

    for path in sorted(FIXTURES.rglob("*.json")):
        walk(json.loads(path.read_text()))
    return sorted(found)


# Reasons the recordings lack, of the kinds two reviews found kept while false.
PLANTED = [
    "This does not break rule 3 and fixes rule 4.",
    "It doesn't move the spawns and fixes rule 4.",
    "It remains a small change that fixes rule 7.",
    "It cannot hurt rule 3 and should produce a fair playtest.",
    "Moving B fixes rule 4 and does not touch rule 12.",
    "A wall alone should fix rule 8.",
    "This fixes rule 3.",
    "This move produced a fair playtest.",
    "This evens the win rates; rule 7 remains unresolved.",
    "Moves B to (10, 8) and fixes rule 7, though it cannot fix rule 12.",
]

# The decision read plainly, apart from the code under test: what is shown may name a rule only
# if it is fixed, speak of fair play only if 12 is, and never doubt while it names one.
_NUMBER = re.compile(r"\brules?\s+(\d+(?:\s*(?:,|and|or|&)\s*(?:and\s+)?\d+)*)", re.I)
_BRACKET = re.compile(r"(\b\w+\s*)?\((\d+(?:,\s*\d+)*)\)")
_PLACE = {"at", "to", "toward", "towards", "near", "from", "around", "by", "of", "between", "in"}
_FAIR = re.compile(
    r"\b(?:fair|unfair|evens?|balanced?|imbalance|one-sided|win rate|advantage)", re.I
)
_DOUBTS = re.compile(r"n't\b|\b(?:not|no|never|cannot|unlikely|alone|remains?|still|only)\b", re.I)


def _named(piece: str) -> set[int]:
    found = {int(n) for m in _NUMBER.finditer(piece) for n in re.findall(r"\d+", m.group(1))}
    for m in _BRACKET.finditer(piece):
        ids = [int(n) for n in m.group(2).split(",")]
        before = (m.group(1) or "").strip().lower()
        if all(i in KNOWN for i in ids) and not (len(ids) == 2 and before in _PLACE):
            found |= set(ids)
    return found


def contradictions(shown: str, fixed: set[int]) -> list[str]:
    found = []
    for piece in re.split(r"[.;]\s*|,\s+but\s+|,\s+though\s+", shown):
        named = _named(piece)
        if named - fixed:
            found.append(f"names rules {sorted(named - fixed)}: {piece!r}")
        if _FAIR.search(piece) and 12 not in fixed:
            found.append(f"speaks of fair play: {piece!r}")
        if (named or _FAIR.search(piece)) and _DOUBTS.search(piece):
            found.append(f"doubts while naming a rule: {piece!r}")
    return found


def test_the_oracle_sees_what_the_reviews_found():
    assert contradictions(PLANTED[0], {4})  # rule 3, and "not"
    assert contradictions(PLANTED[2], {7})  # "remains"
    assert contradictions(PLANTED[7], set())  # fair, 12 not fixed
    assert not contradictions("Moves B to (10, 8) to shorten the walk.", set())


def test_no_recorded_or_planted_reason_is_shown_with_a_contradiction():
    reasons = recorded_reasons() + PLANTED
    assert len(reasons) > 150
    rng = random.Random(590)
    failing_now = {4, 7, 8, 11, 12}
    for reason in reasons:
        for _ in range(6):
            fixed = {i for i in failing_now if rng.random() < 0.4}
            shown = check(reason, fixed)
            assert not contradictions(shown, fixed), (reason, sorted(fixed), shown)


# --- The card ---------------------------------------------------------------------------------

PAPER = Layout.model_validate(json.loads((FIXTURES / "paper-sketch.layout.json").read_text()))


def play(a_wins: int) -> PlaytestResult:
    def one(spawn: str) -> SideResult:
        n = 1000
        return SideResult(
            spawn,
            n,
            a_wins,
            n - a_wins,
            0,
            a_wins / n,
            wilson(a_wins, n),
            10,
            0.3,
            5.0,
            n,
            30.0,
            {"elimination": n},
        )

    return PlaytestResult(
        1, 1000, one("spawn_a"), one("spawn_b"), a_wins / 1000, wilson(a_wins, 1000), 0.3, 5.0,
        30.0, KillZones(4.0, 1, 1, [[0]]),
    )  # fmt: skip


def result(rule_id: int, passed: bool) -> RuleResult:
    return RuleResult(rule_id, f"rule {rule_id}", "must", passed, 0.0, 0.0, "", "")


def a_card(reason: str, after: dict[int, bool], a_wins: int, now: dict[int, bool]) -> dict:
    """Today's play is unfair, so 12 fails now; `now` and `after` hold the other rules."""
    actions = parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": 0.5}])
    rules = [result(i, ok) for i, ok in after.items()]
    option = Option(0, 0, actions, PAPER, 1.0, 0, play(a_wins), rules)
    musts = [i for i, ok in now.items() if not ok and i != 11]  # 11 is a suggest rule
    return card(1, option, PAPER, [*musts, 12], reason, [result(i, ok) for i, ok in now.items()])


def test_the_walkthrough_card_says_nothing_against_its_fixes_12_chip():
    reason = (
        "Moving X evens the walks to X (rule 11), but objective movement alone is unlikely to "
        "correct rule 12."
    )
    shown = a_card(reason, {11: False}, 500, {11: False})
    assert shown["fixes"] == [12]
    assert shown["reason"] == "Fixes rule 12."  # rule 11 still fails, and "unlikely" doubts


def test_a_card_that_fixes_nothing_keeps_only_the_clauses_about_no_rule():
    reason = "Shrinking cover 1 opens the passage, though it cannot fix rule 3."
    shown = a_card(reason, {3: False, 9: False}, 700, {3: False, 9: False})
    assert shown["fixes"] == []
    assert shown["reason"] == "Shrinking the low cover right of spawn B opens the passage."


def test_a_cleared_suggest_rule_counts_as_fixed():
    reason = "Moves X toward B for rules 11 and 12; it keeps the spawns apart."
    shown = a_card(reason, {11: True}, 500, {11: False})
    assert shown["fixes"] == [12]  # 11 is a suggest rule: no chip, but cleared
    assert shown["reason"] == reason


def test_a_card_with_nothing_left_and_no_fix_shows_no_reason():
    assert a_card("This targets rule 12.", {}, 700, {})["reason"] == ""


def test_the_card_label_and_reason_name_no_cover_by_index():
    shown = a_card("Shrinking cover 1 helps (rule 9).", {9: True}, 500, {9: False})
    assert shown["label"] == "Shrink the low cover right of spawn B to 50%"
    assert shown["reason"] == "Shrinking the low cover right of spawn B helps (rule 9)."


# --- Places ---------------------------------------------------------------------------------


def square(x: float, y: float, height: str = "low", fence: bool = False, r: float = 0.5) -> dict:
    corners = [[x - r, y - r], [x + r, y - r], [x + r, y + r], [x - r, y + r]]
    return {"points": corners, "height": height, "fence": fence}


def layout(covers: list[dict], walls: list[tuple] = ()) -> Layout:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [60, 40],
            "walls": [{"a": a, "b": b} for a, b in walls],
            "covers": covers,
            "markers": {"spawn_a": [5, 20], "spawn_b": [55, 20], "objective": [30, 20]},
        }
    )


# (case, covers, walls, cover names, wall names): the decision's table
PLACES = [
    ("one cover right of X", [square(33.5, 20)], [], ["the low cover right of X"], []),
    (
        "two covers right of X: their distances",
        [square(33.5, 20), square(36.5, 20)],
        [],
        ["the low cover 3 m right of X", "the low cover 6 m right of X"],
        [],
    ),
    (
        "same direction and distance: the centre",
        [square(33.5, 21, r=0.5), square(33.5, 19, r=0.5)],
        [],
        ["the low cover at (33.5, 21)", "the low cover at (33.5, 19)"],
        [],
    ),
    ("over spawn B", [square(55, 20, "full")], [], ["the full cover at spawn B"], []),
    ("a fence", [square(2.5, 20, fence=True)], [], ["the low fence left of spawn A"], []),
    ("a diagonal", [square(9, 16)], [], ["the low cover above-right of spawn A"], []),
    ("below X", [square(30, 23.5)], [], ["the low cover below X"], []),
    ("below-left of X", [square(27, 23)], [], ["the low cover below-left of X"], []),
    ("below-right of B", [square(58, 23)], [], ["the low cover below-right of spawn B"], []),
    ("as near A as X: A", [square(17.5, 20)], [], ["the low cover right of spawn A"], []),
    ("0.4 m from X: at X", [square(30.9, 20)], [], ["the low cover at X"], []),
    ("0.6 m from X: right of X", [square(31.1, 20)], [], ["the low cover right of X"], []),
    ("a wall above X", [], [((20, 16), (40, 16))], [], ["the wall above X"]),
    (
        "two walls with one name: their middles",
        [],
        [((26, 16), (34, 16)), ((28, 16), (36, 16))],
        [],
        ["the wall at (30, 16)", "the wall at (32, 16)"],
    ),
]


@pytest.mark.parametrize(("case", "covers", "walls", "cover_names", "wall_names"), PLACES)
def test_each_place_of_the_decision_table(case, covers, walls, cover_names, wall_names):
    places = Places(layout(covers, walls))
    assert (places.covers, places.walls) == (cover_names, wall_names), case


def test_the_sample_maps_give_every_cover_and_wall_its_own_name():
    for name in ("whiteboard-sketch", "paper-sketch", "digital-sketch", "planted-no-cover-a"):
        places = Places(
            Layout.model_validate(json.loads((FIXTURES / f"{name}.layout.json").read_text()))
        )
        assert len(set(places.covers)) == len(places.covers), name
        assert len(set(places.walls)) == len(places.walls), name


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("shrinking cover 0 helps", "shrinking the low cover right of X helps"),
        ("covers 0 and 1", "the low cover right of X and the full cover above spawn A"),
        ("covers 0-1", "the low cover right of X and the full cover above spawn A"),
        ("2.7 m off changed cover 1", "2.7 m off the changed full cover above spawn A"),
        ("a wall 4 m from X, cover 2 m wide", "a wall 4 m from X, cover 2 m wide"),
        ("a full cover 1 x 4 m", "a full cover 1 x 4 m"),
        ("cover 9 and wall 3", "a cover and a wall"),
        ("wall 0 by 2 m", "the wall above X by 2 m"),
        ("covers 1-40", "covers 1-40"),
        ("the screen covers 3 of the spots", "the screen covers 3 of the spots"),
        ("walls 5 and 6 m long", "walls 5 and 6 m long"),
        ("a wall to cover 2 spots", "a wall to cover 2 spots"),
        ("cover #0 and wall #0", "the low cover right of X and the wall above X"),
        ("Move the cover 0 left.", "Move the low cover right of X left."),
        ("Cover 0 blocks the lane.", "The low cover right of X blocks the lane."),
        (
            "The covers 0 and 1 stay.",
            "The low cover right of X and the full cover above spawn A stay.",
        ),
        ("a cover 1x4 m", "a cover 1x4 m"),
        ("a cover 0-1 m high", "a cover 0-1 m high"),
    ],
)
def test_text_names_covers_and_walls_by_place(text, shown):
    places = Places(layout([square(33.5, 20), square(5, 16.5, "full")], [((20, 16), (40, 16))]))
    assert places.text(text) == shown
