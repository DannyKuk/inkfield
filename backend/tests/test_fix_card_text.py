"""A card's text says which rules it fixes only from its chips, keeps the agent's descriptive
clauses, and names covers and walls by place."""

import json
import random
import re
from pathlib import Path
from typing import Any

import pytest

from app.bots.playtest import KillZones, PlaytestResult, SideResult, wilson
from app.fixes.actions import parse_actions
from app.fixes.card_text import REASON_CHARS, shown
from app.fixes.cards import card
from app.fixes.places import Places
from app.fixes.rank import Option
from app.layout import Layout
from app.rules.base import RuleResult

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Layout.model_validate(json.loads((FIXTURES / "paper-sketch.layout.json").read_text()))

# (reason, chips, what the card shows): the decision's table
CASES = [
    ("Targets rule 12. It is unlikely to fully fix it.", [12], "Fixes rule 12."),
    (  # the walkthrough's card 2, under a "Fixes 12" chip
        "Moving X closer to B, but objective movement alone is unlikely to correct rule 12.",
        [12],
        "Fixes rule 12.",
    ),
    ("Fixes rule #7.", [], ""),
    ("Fixes rules 4-7.", [4], "Fixes rule 4."),
    ("It barely fixes rule 4.", [4], "Fixes rule 4."),
    ("It falls short of rule 12.", [], ""),
    ("It may also help the fairness problem in rule 12.", [12], "Fixes rule 12."),
    (
        "Moves X toward A to reduce the large arrival-time gap; rule 11 remains unresolved.",
        [12],
        "Fixes rule 12.",
    ),
    (
        "Move B east to increase separation and break the spawn-to-spawn sightline, addressing "
        "rules 1, 2 and 5.",
        [1, 2, 5],
        "Move B east to increase separation and break the spawn-to-spawn sightline. "
        "Fixes rules 1, 2 and 5.",
    ),
    (
        "These two screens interrupt the long diagonal sightline; this targets rule 8.",
        [12],
        "These two screens interrupt the long diagonal sightline. Fixes rule 12.",
    ),
    (
        "Rule 11: moving B a little north is a small adjustment.",
        [],
        "Moving B a little north is a small adjustment.",
    ),
    (  # the tail code adds to a reason that cites no rule
        "Shrinking cover 1 opens the passage. (rules 9, 11)",
        [9],
        "Shrinking cover 1 opens the passage. Fixes rule 9.",
    ),
    ("Move B slightly toward the middle to reduce A's win advantage.", [12], "Fixes rule 12."),
    ("Moves B to (10, 8) to shorten the walk to X.", [], ""),
    ("Adds a wall, which blocks the long lane (8).", [8], "Adds a wall. Fixes rule 8."),
    (
        "Adds a wall, which blocks the long lane.",
        [8],
        "Adds a wall. This blocks the long lane. Fixes rule 8.",
    ),
]


@pytest.mark.parametrize(("reason", "chips", "text"), CASES)
def test_each_case_of_the_decision_table(reason, chips, text):
    assert shown(reason, chips) == text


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


# Reasons the recordings lack, of the kinds the reviews found kept while false.
PLANTED = [
    "This does not break rule 3 and fixes rule 4.",
    "It doesn't move the spawns and fixes rule 4.",
    "It remains a small change that fixes rule 7.",
    "It cannot hurt rule 3 and should produce a fair playtest.",
    "Moving B fixes rule 4 and does not touch rule 12.",
    "A wall alone should fix rule 8.",
    "This move produced a fair playtest.",
    "This evens the win rates; rule 7 remains unresolved.",
    "Moves B to (10, 8) and fixes rule 7, though it cannot fix rule 12.",
    "Targets rule 12. It is unlikely to fully fix it.",
    "Adds cover near X. This will not fix it.",
    "Fixes rule #7.",
    "Adds cover near X (#4).",
    "Fixes rules 4-7.",
    "Adds cover near X (4-7).",
    "Fixes rules 4 to 7.",
    "Adds cover near X (4 to 7).",
    "Fixes rules 4/7.",
    "Adds cover near X (4/7).",
    "Moves X west – 7.",
    "It barely fixes rule 4.",
    "It hardly changes the lane for rule 9.",
    "It falls short of rule 12.",
    "It worsens the timing of rule 11 a little.",
    "It may also help the fairness problem in rule 12.",
    "Moves X toward A to reduce the large arrival-time gap; rule 11 remains unresolved.",
    "Opens the lane; A's side gets the advantage back.",
    "Shrinking cover 1 opens the passage, though spawns stay one-sided.",
    "Opens the lane; the sides end up one sided.",
    "Moves X west, which evened the walks.",
]

# The decision read plainly, by word, apart from the code under test.
_DOUBT = set(
    "not no never nor neither cannot unlikely alone remain remains remained remaining still only "
    "partly partial partially limited insufficient fail fails failed failing failure barely "
    "hardly worsen worsens worsened worsening may might could perhaps possibly try tries tried "
    "trying aim aims aimed aiming hope hopes hoped hoping hopefully should likely probably".split()
)
_FAIR = set(
    "fair fairer fairly fairness unfair unfairly even evens evenly evened evening uneven balance "
    "balanced "
    "balances balancing imbalance imbalanced unbalanced advantage advantages disadvantage "
    "disadvantaged".split()
)
_FAIR_PAIRS = {"one sided", "win rate", "win rates", "win share", "win split", "losing side"}
_FAIR_PAIRS |= {"winning side"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+(?:['’][a-z]+)?", text.lower())


def wrong(text: str, chips: set[int]) -> list[str]:
    """What the shown text gets wrong for a card with these chips."""
    found = []
    m = re.search(r"(?:^| )(Fixes rules? [\d, and]+\.)$", text)
    head = text[: m.start()] if m else text
    if (m and {int(n) for n in re.findall(r"\d+", m.group(1))}) != (chips or None):
        found.append(f"the chip sentence does not name exactly {sorted(chips)}")
    words = _words(text)
    pairs = {f"{a} {b}" for a, b in zip(words, words[1:], strict=False)}
    if any(w.startswith("rule") for w in _words(head)) or re.search(r"#\s*\d", head):
        found.append("names a rule outside the chip sentence")
    if 12 not in chips and (_FAIR & set(words) or _FAIR_PAIRS & pairs):
        found.append("speaks of fair play")
    if _DOUBT & set(words) or "short of" in pairs or any(re.search(r"n['’]t$", w) for w in words):
        found.append("doubts or hedges")
    if any(not re.search(r"[a-z]{2}", s, re.I) for s in re.split(r"(?<=\.)\s+", head) if s):
        found.append("keeps a piece with no word")
    return found


def test_the_oracle_sees_what_the_reviews_found():
    assert wrong("Fixes rule 4.", {4}) == []
    assert wrong("", set()) == []
    assert wrong("Adds cover. Fixes rule 4.", {4, 7})
    assert wrong("Adds cover for rule 7. Fixes rule 4.", {4})
    assert wrong("It barely helps. Fixes rule 4.", {4})
    assert wrong("It falls short of X. Fixes rule 4.", {4})
    assert wrong("It doesn't move spawns. Fixes rule 4.", {4})
    assert wrong("It evens the win rates.", set())
    assert wrong("Adds cover. 7. Fixes rule 4.", {4})
    assert wrong("Fixes rule #7.", set())


def test_no_recorded_or_planted_reason_is_shown_wrong():
    reasons = recorded_reasons() + PLANTED
    assert len(reasons) > 150
    rng = random.Random(590)
    failing = [1, 2, 3, 4, 5, 7, 8, 9, 11, 12]
    name = Places(PAPER).text
    for reason in reasons:
        for _ in range(6):
            chips = [i for i in failing if rng.random() < 0.4]
            text = shown(reason, chips, name)
            assert not wrong(text, set(chips)), (reason, chips, text)
            assert len(text) <= REASON_CHARS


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


def a_card(reason: str, after: dict[int, bool], a_wins: int, failing: list[int]) -> dict:
    """Today's play is unfair, so 12 fails now with the must rules in `failing`."""
    actions = parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": 0.5}])
    rules = [result(i, ok) for i, ok in after.items()]
    option = Option(0, 0, actions, PAPER, 1.0, 0, play(a_wins), rules)
    return card(1, option, PAPER, [*failing, 12], reason)


def test_the_walkthrough_card_says_nothing_against_its_fixes_12_chip():
    reason = (
        "Moving X evens the walks to X (rule 11), but objective movement alone is unlikely to "
        "correct rule 12."
    )
    shown_card = a_card(reason, {11: False}, 500, [])
    assert shown_card["fixes"] == [12]
    assert shown_card["reason"] == "Fixes rule 12."


def test_a_card_that_fixes_nothing_keeps_its_description_and_names_covers_by_place():
    reason = "Shrinking cover 1 opens the passage; it keeps the spawns apart. (rule 9)"
    shown_card = a_card(reason, {9: False}, 700, [9])
    assert shown_card["fixes"] == []
    assert shown_card["reason"] == (
        "Shrinking the low cover right of spawn B opens the passage. It keeps the spawns apart."
    )


def test_a_card_with_nothing_left_and_no_fix_shows_no_reason():
    assert a_card("This targets rule 12.", {}, 700, [])["reason"] == ""


def test_the_card_label_and_reason_name_no_cover_by_index():
    shown_card = a_card("Shrinking cover 1 opens the lane. (rule 9)", {9: True}, 700, [9])
    assert shown_card["label"] == "Shrink the low cover right of spawn B to 50%"
    assert shown_card["reason"] == (
        "Shrinking the low cover right of spawn B opens the lane. Fixes rule 9."
    )


def test_a_long_reason_is_cut_before_the_chip_sentence():
    reason = " ".join(["Moves spawn B east past the long wall to open the north lane."] * 6)
    text = a_card(reason, {1: True, 2: True, 5: True}, 500, [1, 2, 5])["reason"]
    assert len(text) <= REASON_CHARS
    assert text.endswith("... Fixes rules 1, 2, 5 and 12.")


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
