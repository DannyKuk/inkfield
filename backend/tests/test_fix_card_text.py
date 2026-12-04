"""A card's text is written by code from its chips, never from the agent's words; covers and
walls are named by place."""

import json
from pathlib import Path

import pytest

from app.bots.playtest import KillZones, PlaytestResult, SideResult, wilson
from app.fixes.actions import parse_actions
from app.fixes.card_text import NOTHING, rule_names, shown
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


def result(rule_id: int, passed: bool, kind: str = "must") -> RuleResult:
    return RuleResult(rule_id, f"rule {rule_id}", kind, passed, 0.0, 0.0, "", "")


def a_card(
    after: dict[int, bool],
    a_wins: int,
    failing: list[int],
    before: dict[int, bool] | None = None,
    fair_now: bool = False,
) -> dict:
    """Today's play is unfair (12 fails now) unless `fair_now`; the rules in `failing` fail now.
    `before` is every rule's result today, by default as `failing` says (11 is a suggestion)."""
    actions = parse_actions(3, [{"action": "resize_cover", "index": 1, "factor": 0.5}])
    kind = lambda i: "suggest" if i == 11 else "must"  # noqa: E731
    rules = [result(i, ok, kind(i)) for i, ok in after.items()]
    today = before if before is not None else {i: i not in failing for i in after}
    now = [result(i, ok, kind(i)) for i, ok in today.items()]
    option = Option(0, 0, actions, PAPER, 1.0, 0, play(a_wins), rules)
    return card(1, option, PAPER, failing if fair_now else [*failing, 12], now)


def test_the_walkthrough_card_says_nothing_against_its_fixes_12_chip():
    shown_card = a_card({11: False}, 500, [], before={11: False})
    assert shown_card["fixes"] == [12]
    assert shown_card["reason"] == "Fixes rule 12 (Bots say fair)."


def test_a_card_that_fixes_nothing_and_improves_nothing_says_so():
    shown_card = a_card({9: False}, 700, [9])
    assert shown_card["fixes"] == [] and shown_card["reason"] == NOTHING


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
        "same direction and distance: one of them",
        [square(33.5, 21, r=0.5), square(33.5, 19, r=0.5)],
        [],
        ["one of the low covers 3 m right of X"] * 2,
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
        "two walls with one name: one of them",
        [],
        [((26, 16), (34, 16)), ((28, 16), (36, 16))],
        [],
        ["one of the walls 4 m above X"] * 2,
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
        (
            "2.7 m off cover 0, to keep 2 m clear",
            "2.7 m off the low cover right of X, to keep 2 m clear",
        ),
        (
            "1.5 m away from changed cover 1, to keep 2 m clear",
            "1.5 m away from the changed full cover above spawn A, to keep 2 m clear",
        ),
        ("3 m off wall 0, to keep 2 m clear", "3 m off the wall above X, to keep 2 m clear"),
        (
            "1 m off changed wall 0; 2 m away from spawn B",
            "1 m off the changed wall above X; 2 m away from spawn B",
        ),
        ("cover 9 and wall 3", "cover 9 and wall 3"),
        ("off the new cover at (3, 4)", "off the new cover"),
    ],
)
def test_a_snap_note_names_covers_and_walls_by_place(text, shown):
    places = Places(layout([square(33.5, 20), square(5, 16.5, "full")], [((20, 16), (40, 16))]))
    assert places.text(text) == shown


# --- Rules a change breaks -----------------------------------------------------------------------


def test_a_suggestion_that_passes_now_and_fails_after_is_named_on_the_card():
    shown_card = a_card({11: False}, 500, [], before={11: True})
    assert shown_card["fixes"] == [12] and shown_card["breaks"] == [11]
    assert shown_card["reason"] == (
        "Fixes rule 12 (Bots say fair). Breaks rule 11 (Similar timing to X, suggestion)."
    )


def test_a_rule_that_fails_now_is_not_a_break():
    shown_card = a_card({11: False, 4: False}, 500, [4], before={11: False, 4: False})
    assert shown_card["breaks"] == [] and "Breaks" not in shown_card["reason"]


def test_must_breaks_come_before_suggestions_then_by_id():
    after = {3: False, 9: False, 11: False}
    shown_card = a_card(after, 500, [], before={3: True, 9: True, 11: True})
    assert shown_card["breaks"] == [3, 9, 11]
    assert shown_card["reason"] == (
        "Fixes rule 12 (Bots say fair). Breaks rules 3 (No spawn camping, must), "
        "9 (Passages wide enough, must) and 11 (Similar timing to X, suggestion)."
    )


def test_unfair_after_a_fair_map_breaks_rule_12():
    shown_card = a_card({9: True}, 700, [9], before={9: False}, fair_now=True)
    assert shown_card["fixes"] == [9] and shown_card["breaks"] == [12]
    assert shown_card["reason"] == (
        "Fixes rule 9 (Passages wide enough). Breaks rule 12 (Bots say fair, must)."
    )


def test_a_card_with_only_breaks_says_it_improves_nothing_then_the_breaks():
    shown_card = a_card({11: False}, 700, [], before={11: True}, fair_now=True)
    assert shown_card["reason"].startswith(
        f"{NOTHING} Breaks rules 12 (Bots say fair, must) and 11"
    )


@pytest.mark.parametrize(
    ("fixes", "broken", "text"),
    [
        ([], [], ""),
        (
            [4],
            [(11, "suggest")],
            "Fixes rule 4 (X has cover). Breaks rule 11 (Similar timing to X, suggestion).",
        ),
        ([], [(11, "suggest")], "Breaks rule 11 (Similar timing to X, suggestion)."),
        (
            [],
            [(3, "must"), (11, "suggest")],
            "Breaks rules 3 (No spawn camping, must) and 11 (Similar timing to X, suggestion).",
        ),
        ([], [(99, "suggest")], "Breaks rule 99 (suggestion)."),
    ],
)
def test_the_text_of_fixes_and_breaks(fixes, broken, text):
    assert shown(fixes, broken) == text


def test_a_fence_card_names_the_rules_its_fences_break():
    from app.fixes import fences

    today = [result(11, True, "suggest"), result(4, False, "suggest")]
    shown_card = fences._card(
        "fence_1", "label", 1.0, [], PAPER, PAPER, play(500), [12], "Closes a gap.", today
    )
    assert shown_card["breaks"] == [11]
    assert shown_card["reason"] == "Closes a gap. Breaks rule 11 (Similar timing to X, suggestion)."
