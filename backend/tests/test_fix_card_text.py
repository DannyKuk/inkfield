"""A card's text is written by code from its chips, never from the agent's words; covers and
walls are named by place."""

import json
import random
import re
from pathlib import Path
from typing import Any

import pytest

from app.bots.playtest import KillZones, PlaytestResult, SideResult, wilson
from app.fixes.actions import parse_actions
from app.fixes.card_text import rule_names, shown
from app.fixes.cards import card
from app.fixes.places import Places
from app.fixes.rank import Option
from app.layout import Layout
from app.rules.base import RuleResult

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate(json.loads((FIXTURES / "paper-sketch.layout.json").read_text()))

# (chips, what the card shows): the decision's table
CASES = [
    ([12], "Fixes rule 12 (Bots say fair)."),
    ([4], "Fixes rule 4 (X has cover)."),
    (
        [1, 2, 5],
        "Fixes rules 1 (Spawns far apart), 2 (Spawns can't see each other) and 5 (X not "
        "visible from a spawn).",
    ),
    ([9, 12], "Fixes rules 9 (Passages wide enough) and 12 (Bots say fair)."),
    ([], ""),
]


@pytest.mark.parametrize(("chips", "text"), CASES)
def test_the_text_is_the_chip_sentence(chips, text):
    assert shown(chips) == text


def test_every_rule_has_a_short_name():
    assert all(rule_names().values())
    assert rule_names()[12] == "Bots say fair"


def test_an_unknown_rule_id_shows_without_a_name():
    assert shown([99]) == "Fixes rule 99."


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


# Words the agent used, recorded and of the kinds the reviews found kept while false
PLANTED = [
    "This does not break rule 3 and fixes rule 4.",
    "It remains a small change that fixes rule 7.",
    "Moving B fixes rule 4 and does not touch rule 12.",
    "A wall alone should fix rule 8.",
    "This move produced a fair playtest.",
    "Moves X toward A to reduce the large arrival-time gap; rule 11 remains unresolved.",
    "Shrinking cover 1 opens the passage, though spawns stay one-sided.",
    "Moves X west, which evened the walks.",
]


def test_the_shown_text_holds_none_of_the_agents_words():
    reasons = recorded_reasons() + PLANTED
    assert len(reasons) > 100
    rng = random.Random(590)
    failing = [1, 2, 3, 4, 5, 7, 8, 9, 11, 12]
    code_words = {"fixes", "rule", "rules", "and"}
    for names in rule_names().values():
        code_words |= set(re.findall(r"[a-z]+(?:'[a-z]+)?", names.lower()))
    for reason in reasons:
        agent = set(re.findall(r"[a-z]+(?:'[a-z]+)?", reason.lower())) - code_words
        for _ in range(4):
            chips = [i for i in failing if rng.random() < 0.4]
            text = shown(chips)
            words = set(re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower()))
            assert not words & agent, (reason, chips, text)
            numbers = [int(n) for n in re.findall(r"(\d+) \(", text)]
            assert numbers == chips and (text == "" if not chips else text.endswith(")."))


# --- The card ---------------------------------------------------------------------------------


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


def a_card(after: dict[int, bool], a_wins: int, failing: list[int]) -> dict:
    """Today's play is unfair, so 12 fails now with the must rules in `failing`."""
    actions = parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": 0.5}])
    rules = [result(i, ok) for i, ok in after.items()]
    option = Option(0, 0, actions, PAPER, 1.0, 0, play(a_wins), rules)
    return card(1, option, PAPER, [*failing, 12])


def test_the_walkthrough_card_says_nothing_against_its_fixes_12_chip():
    shown_card = a_card({11: False}, 500, [])
    assert shown_card["fixes"] == [12]
    assert shown_card["reason"] == "Fixes rule 12 (Bots say fair)."


def test_a_card_that_fixes_nothing_shows_no_text():
    shown_card = a_card({9: False}, 700, [9])
    assert shown_card["fixes"] == [] and shown_card["reason"] == ""


def test_the_card_label_names_no_cover_by_index():
    shown_card = a_card({9: True}, 700, [9])
    assert shown_card["label"] == "Shrink the low cover right of spawn B to 50%"
    assert shown_card["reason"] == "Fixes rule 9 (Passages wide enough)."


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
        ("cover 9 and wall 3", "cover 9 and wall 3"),
        ("covers 1 and 9", "covers 1 and 9"),
        ("a wall to cover 2 approaches", "a wall to cover 2 approaches"),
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
