"""The Openings step's low fence: which gaps get a card, its shape, and the checks it passes."""

import math

import numpy as np
import pytest
from pydantic import ValidationError

from app.agent import check_stage, stubs
from app.agent.fix_contract import openings_ask
from app.bots import Arena
from app.fixes import fences
from app.fixes.actions import ActionRefused, AddCover, parse_actions
from app.fixes.fences import (
    ALL_ID,
    HALF_THICKNESS_M,
    AddFence,
    add_fence,
    applied,
    fence_cards,
    fence_points,
    no_bots,
    openings,
)
from app.layout import Layout
from app.rules.base import check
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import cut_off_ground, map_area, open_gaps
from tests.test_map_area import SLANTED, sample
from tests.test_map_area_question import ASKED, slant_gap
from tests.test_rules_geometry import make

pytestmark = pytest.mark.real_stages  # the real rules engine for every check

FAIR = stubs.playtest(5)
UNFAIR = stubs.playtest(1)


def answered(layout: Layout) -> Layout:
    """Every cut-off region called outside, so its gaps are open gaps."""
    points = [c.point for c in cut_off_ground(layout, Grid.from_layout(layout))]
    return layout.model_copy(update={"outside": [*layout.outside, *points]})


def cards(layout: Layout, playtest=FAIR, play=None) -> dict:
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    return fence_cards(
        layout, report, playtest, play or no_bots(playtest, check_stage.check_layout)
    )


def slanted(**markers) -> Layout:
    return answered(make(**{**SLANTED, **markers}))


def test_a_slanted_gap_gets_one_card_with_the_fence_along_its_closing():
    found = cards(slanted())
    (card,) = found["options"]
    assert card["id"] == "fence_1" and card["cost"] == 3.0
    assert (
        card["label"]
        == "Add a low fence across the 3.2 m opening at (7, 31.8), 12.1 m from spawn A"
    )
    assert card["actions"] == [{"action": "add_fence", "a": [6.0, 30.5], "b": [8.0, 33.0]}]
    fence = card["after"]["covers"][-1]
    points = [list(p) for p in fence_points((6, 30.5), (8, 33))]
    assert fence == {"points": points, "height": "low", "fence": True}
    assert card["before"]["covers"] == [] and found["notes"] == []


@pytest.mark.parametrize("a, b", [((6.0, 30.5), (8.0, 33.0)), ((25.0, 35.0), (25.0, 32.0))])
def test_the_fence_runs_end_to_end_just_under_a_wall_thick(a, b):
    p = fence_points(a, b)
    assert math.dist(p[0], p[3]) == pytest.approx(2 * HALF_THICKNESS_M, abs=2e-3)  # across
    assert math.dist(p[0], p[1]) == pytest.approx(math.dist(a, b), abs=2e-3)  # no overhang
    mid = lambda u, v: ((u[0] + v[0]) / 2, (u[1] + v[1]) / 2)  # noqa: E731
    assert math.dist(mid(p[0], p[3]), a) < 1e-3 and math.dist(mid(p[1], p[2]), b) < 1e-3
    assert 2 * HALF_THICKNESS_M < 0.4


def test_a_straight_gap_gets_a_card_that_add_cover_would_refuse():
    layout = answered(ASKED["l-outline"][0])
    (card,) = cards(layout)["options"]
    assert card["actions"][0]["a"] == [25.0, 35.0] and card["actions"][0]["b"] == [25.0, 32.0]
    with pytest.raises(ValidationError, match="sides must be 0.5"):  # 0.4 m across the gap
        AddCover(action="add_cover", points=fence_points((25, 35), (25, 32)), height="low")


LAYOUTS = {
    "paper": lambda: sample("paper"),
    "slanted": slanted,
    "l-outline": lambda: answered(ASKED["l-outline"][0]),
    "two-regions": lambda: answered(ASKED["two-regions"][0]),
    "two-gaps-one-region": lambda: answered(ASKED["two-gaps-one-region"][0]),
    "slant-gap-3.9": lambda: answered(slant_gap(3.9)),
    "slant-gap-1.2": lambda: answered(slant_gap(1.2)),
}


@pytest.mark.parametrize("name", LAYOUTS)
def test_the_fence_leaves_the_map_area_and_the_rules_as_they_were(name):
    layout = LAYOUTS[name]()
    config = load_config()
    on_map = map_area(layout, Grid.from_layout(layout), config)
    gaps = openings(layout)
    assert gaps
    rules = {r.id: (r.passed, r.value) for r in check(layout)}
    for a, b in gaps:
        after = add_fence(layout, AddFence(a=a, b=b))
        grid = Grid.from_layout(after)
        fenced_on_map = map_area(after, grid, config)
        assert (fenced_on_map == on_map).all()
        assert {r.id: (r.passed, r.value) for r in check(after)} == rules
        assert openings(after) == [g for g in gaps if g != (a, b)]  # fenced: offered no more
        # the barrier stays: the scene still finds the closing as an open gap
        barrier = open_gaps(after, grid, ~fenced_on_map, config["map_area"]["max_gap_m"])
        assert any({p for p in g} == {a, b} for g in barrier)


def test_a_thicker_fence_would_bring_the_ground_behind_back_onto_the_map():
    layout = LAYOUTS["two-gaps-one-region"]()
    (a, b), _ = openings(layout)
    n = np.array([-(b[1] - a[1]), b[0] - a[0]]) / math.dist(a, b) * 0.25
    thick = [tuple(np.add(a, -n)), tuple(np.add(b, -n)), tuple(np.add(b, n)), tuple(np.add(a, n))]
    data = layout.model_dump()
    after = Layout.model_validate({**data, "covers": [{"points": thick, "height": "low"}]})
    grid = Grid.from_layout(layout)
    assert map_area(after, grid).sum() > map_area(layout, grid).sum()


@pytest.mark.parametrize(
    "layout",
    [
        make(**SLANTED),  # not answered: the gap is not closed
        answered(slant_gap(1.0)),  # the walk grid shuts it
        sample("digital"),  # no gap in the outline
        make(size=(40.0, 30.0), a=(5, 5), b=(35, 25), x=(20, 15)),  # no walls
    ],
    ids=["unanswered", "grid-shut", "digital", "no-walls"],
)
def test_no_open_gap_no_card(layout):
    assert openings(layout) == []
    found = cards(layout)  # an open edge on the box may still get a border card (test_border)
    assert all(o["actions"][0]["action"] == "add_border" for o in found["options"])
    assert found["notes"] == []


def test_two_gaps_give_two_cards_widest_first():
    layout = LAYOUTS["two-regions"]()
    found = cards(layout)
    assert [c["id"] for c in found["options"]] == ["fence_1", "fence_2"]
    assert [c["label"][:39] for c in found["options"]] == [
        "Add a low fence across the 3.9 m openin",
        "Add a low fence across the 3.6 m openin",
    ]
    after = Layout.model_validate(found["options"][0]["after"])
    (left,) = cards(after)["options"]  # the step comes back with the other
    assert left["label"].startswith("Add a low fence across the 3.6 m opening")


def test_a_cover_already_in_the_gap_gets_no_card():
    crate = [[6.5, 31.0], [7.5, 31.0], [7.5, 32.0], [6.5, 32.0]]
    layout = slanted().model_copy(update={"covers": []})
    data = layout.model_dump()
    layout = Layout.model_validate({**data, "covers": [{"points": crate, "height": "low"}]})
    assert openings(layout) == []


def test_a_fence_near_x_is_refused_by_the_keep_out_and_gets_no_card():
    found = cards(slanted(x=(9.34, 29.88)))  # 3 m inside the gap's middle
    assert found["options"] == []
    (note,) = found["notes"]
    assert note.startswith("No fence at the 3.2 m opening")
    assert "2.8 m from X; changed cover and walls stay 4 m from each spawn and X" in note


def test_a_gap_fence_that_shifts_a_must_rule_the_wrong_way_leaves_only_the_border_card():
    found = cards(answered(ASKED["corner-door-110"][0]))
    # the gap gets none; the open edge round the box, grown 4.2 m past B, gets its own
    assert [o["actions"][0]["action"] for o in found["options"]] == ["add_border"]
    assert found["notes"][0].startswith("No fence at the 3.2 m opening")
    assert "rule 1 (Spawns far apart) fails before and gets worse after" in found["notes"][0]


def test_a_fence_that_adds_a_miss_is_hidden():
    def unfair_play(layouts):
        return [(0, UNFAIR) for _ in layouts]

    layout = slanted()
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    rules = [{**r, "passed": True} for r in report["rules"]]
    found = fence_cards(layout, {**report, "rules": rules}, FAIR, unfair_play)
    assert found["options"] == []
    assert found["notes"] == [
        "No fence at the 3.2 m opening at (7, 31.8), 12.1 m from spawn A: the map misses the "
        "goal more with it (0 → 1)."
    ]


def shares(normal: float, swapped: float, pooled: float) -> dict:
    return {
        **FAIR,
        "normal": {**FAIR["normal"], "a_win_rate": normal},
        "swapped": {**FAIR["swapped"], "a_win_rate": swapped},
        "spawn_a_win_rate": pooled,
    }


def test_a_fence_that_takes_an_unfair_play_to_a_far_one_is_hidden():
    layout = slanted()
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    rules = [{**r, "passed": True} for r in report["rules"]]
    report = {**report, "rules": rules}
    now = shares(0.6, 0.5, 0.55)  # unfair, one miss
    found = fence_cards(layout, report, now, lambda ls: [(0, shares(0.7, 0.5, 0.6)) for _ in ls])
    assert found["options"] == []
    assert found["notes"][0].endswith("the map misses the goal more with it (1 → 2).")
    same = fence_cards(layout, report, now, lambda ls: [(0, shares(0.64, 0.5, 0.57)) for _ in ls])
    assert len(same["options"]) == 1  # still unfair, not far: no miss added


def test_the_card_shows_the_bots_numbers_of_the_fence():
    found = cards(slanted(), playtest=UNFAIR, play=lambda layouts: [(0, FAIR) for _ in layouts])
    (card,) = found["options"]
    assert card["normal"]["a_win_rate"] == FAIR["normal"]["a_win_rate"]
    assert 12 in found["failing"] and 12 in card["fixes"]  # fair with the fence


def test_the_card_carries_the_rounds_the_bots_played_and_whether_they_stopped_early():
    played = {**FAIR, "rounds": 34, "capped": True}
    found = cards(slanted(), playtest=UNFAIR, play=lambda layouts: [(0, played) for _ in layouts])
    (card,) = found["options"]
    assert card["rounds_played"] == 34 and card["capped"] is True


def test_rules_and_bots_read_an_approved_fence_as_low_cover():
    layout = slanted(x=(10.9, 28.63))  # X 5 m inside the gap
    ((a, b),) = openings(layout)
    after = add_fence(layout, AddFence(a=a, b=b))
    assert after.covers[-1].height == "low"
    rule_4 = lambda lay: next(r for r in check(lay) if r.id == 4).passed  # noqa: E731
    assert (rule_4(layout), rule_4(after)) == (False, True)  # the fence is X's cover
    before_bots, after_bots = Arena(layout), Arena(after)
    assert (after_bots.grid.blocked & ~before_bots.grid.blocked).any()  # blocks walking
    assert (after_bots.cover & ~before_bots.cover).any()  # and bots take cover at it


def test_the_fence_flag_changes_nothing_for_rules_and_bots():
    layout = slanted(x=(10.9, 28.63))
    ((a, b),) = openings(layout)
    after = add_fence(layout, AddFence(a=a, b=b))
    assert after.covers[-1].fence is True
    plain = after.model_copy(
        update={"covers": [c.model_copy(update={"fence": False}) for c in after.covers]}
    )
    assert check(after) == check(plain)
    fenced_bots, plain_bots = Arena(after), Arena(plain)
    assert (fenced_bots.grid.blocked == plain_bots.grid.blocked).all()
    assert (fenced_bots.cover == plain_bots.cover).all()


def test_luna_cannot_propose_a_fence():
    raw = [{"action": "add_fence", "a": [6.0, 30.5], "b": [8.0, 33.0]}]
    for round_no in (1, 2, 3, 4):
        with pytest.raises(ActionRefused, match="unknown action 'add_fence'"):
            parse_actions(round_no, raw)


def test_applying_the_card_gives_its_after():
    layout = slanted()
    (card,) = cards(layout)["options"]
    assert applied(layout.model_dump(mode="json"), card) == card["after"]


def test_the_question_takes_one_to_three_cards_and_no_stop():
    (card,) = cards(slanted())["options"]
    ask = openings_ask({"options": [card], "notes": ["a note."], "failing": [3]})
    assert (ask["kind"], ask["skip"], ask["stop"], ask["retry"]) == ("openings", "skip", None, None)
    assert (
        ask["escalation"] == "a note."
        and ask["question"] == "Show the map's edge with a low fence?"
    )
    with pytest.raises(ValidationError):
        openings_ask({"options": [], "notes": [], "failing": []})


def test_an_opening_closed_from_both_its_ends_gets_one_card(monkeypatch: pytest.MonkeyPatch):
    gap = ((8.4, 12.4), (10.107, 10.96))
    twice = (gap, (gap[1], (8.4, 12.399999999999999)))  # the read's paper sample: float noise
    monkeypatch.setattr("app.fixes.fences.open_gaps", lambda *_: twice)
    assert openings(slanted()) == [gap]


def test_a_refused_widest_gap_lets_the_next_one_have_the_card(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.fixes.fences.MAX_CARDS", 1)
    layout = answered(ASKED["two-regions"][0])
    layout = layout.model_copy(
        update={"markers": layout.markers.model_copy(update={"objective": (36.0, 25.0)})}
    )
    found = cards(layout)  # X 3.7 m from the 3.9 m gap's middle: its fence breaks the keep-out
    (card,) = found["options"]
    assert card["label"].startswith("Add a low fence across the 3.6 m opening")
    (note,) = found["notes"]
    assert note.startswith("No fence at the 3.9 m opening") and "from X" in note


def test_a_hidden_widest_gap_lets_the_next_one_have_the_card(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.fixes.fences.MAX_CARDS", 1)
    plays: list[int] = []

    def play(layouts):  # the first fence played makes the map unfair, the next one doesn't
        plays.append(len(layouts))
        return [(0, UNFAIR if len(plays) == 1 else FAIR) for _ in layouts]

    layout = LAYOUTS["two-regions"]()
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    passing = {**report, "rules": [{**r, "passed": True} for r in report["rules"]]}
    found = fence_cards(layout, passing, FAIR, play)
    (card,) = found["options"]
    assert card["label"].startswith("Add a low fence across the 3.6 m opening")
    assert plays == [1, 1] and found["notes"][0].startswith("No fence at the 3.9 m opening")


def all_cards(layout: Layout, playtest=FAIR, play=None) -> dict:
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    play = play or no_bots(playtest, check_stage.check_layout)
    return fence_cards(layout, report, playtest, play, with_all=True)


def test_one_gap_gets_no_card_for_all_openings():
    found = all_cards(slanted())
    assert [o["id"] for o in found["options"]] == ["fence_1"]
    assert found["notes"] == []


def test_two_gaps_get_a_first_card_that_fences_both_in_one_change():
    layout = LAYOUTS["two-regions"]()
    plays: list[int] = []

    def play(layouts):
        plays.append(len(layouts))
        return [(0, FAIR) for _ in layouts]

    found = all_cards(layout, play=play)
    every, one, two = found["options"]
    assert cards(layout)["options"] == [one, two]  # the single cards as without it
    assert (every["id"], every["label"], every["cost"]) == (ALL_ID, "Fence all openings", 6.0)
    assert every["actions"] == one["actions"] + two["actions"]
    added = every["after"]["covers"][len(layout.covers) :]
    assert added == [one["after"]["covers"][-1], two["after"]["covers"][-1]]
    assert plays == [3]  # the single cards and the all-fenced map in one batch
    assert applied(layout.model_dump(mode="json"), every) == every["after"]
    assert found["notes"] == []
    assert all_cards(Layout.model_validate(every["after"]))["options"] == []  # nothing left


def test_a_gap_whose_fence_is_refused_leaves_one_fence_and_no_card_for_all():
    layout = answered(ASKED["two-regions"][0])
    layout = layout.model_copy(
        update={"markers": layout.markers.model_copy(update={"objective": (36.0, 25.0)})}
    )
    found = all_cards(layout)  # X 3.7 m from the 3.9 m gap's middle: its fence breaks the keep-out
    (card,) = found["options"]
    assert card["id"] == "fence_1"
    assert card["label"].startswith("Add a low fence across the 3.6 m opening")
    (note,) = found["notes"]
    assert note.startswith("No fence at the 3.9 m opening") and "from X" in note


def test_with_one_of_three_refused_the_card_fences_the_other_two(monkeypatch: pytest.MonkeyPatch):
    layout = LAYOUTS["two-regions"]()
    x, y = layout.markers.objective
    near_x = fences._Candidate(
        "near X", "1 m opening by X", AddFence(a=(x - 0.5, y + 1), b=(x + 0.5, y + 1)), ""
    )
    real = fences._candidates
    monkeypatch.setattr(fences, "_candidates", lambda before: [*real(before), near_x])
    found = all_cards(layout)
    every, *singles = found["options"]
    assert (every["label"], every["cost"]) == ("Fence 2 of the 3 openings", 6.0)
    assert every["actions"] == [a for s in singles for a in s["actions"]]
    (note,) = found["notes"]
    assert note.startswith("No fence at the 1 m opening by X")


def test_fences_refused_together_get_no_card_for_all(monkeypatch: pytest.MonkeyPatch):
    real = fences.check_change

    def check_change(before, after, measured=None):
        if len(after.covers) - len(before.covers) > 1:
            raise ActionRefused("rule 1 (Spawns far apart) passed before and fails after")
        return real(before, after, measured)

    monkeypatch.setattr(fences, "check_change", check_change)
    found = all_cards(LAYOUTS["two-regions"]())
    assert [o["id"] for o in found["options"]] == ["fence_1", "fence_2"]
    assert found["notes"] == [
        "No fence for all openings at once: rule 1 (Spawns far apart) passed before and fails after"
    ]


def test_fences_that_add_a_miss_together_get_no_card_for_all():
    layout = LAYOUTS["two-regions"]()
    report = check_stage.check_layout(layout.model_dump(mode="json"))
    passing = {**report, "rules": [{**r, "passed": True} for r in report["rules"]]}

    def play(layouts):  # the two fences alone keep it fair, both together don't
        return [(0, UNFAIR if both(layout, lay) else FAIR) for lay in layouts]

    found = fence_cards(layout, passing, FAIR, play, with_all=True)
    assert [o["id"] for o in found["options"]] == ["fence_1", "fence_2"]
    assert found["notes"] == [
        "No fence for all openings at once: the map misses the goal more with them (0 → 1)."
    ]


def test_the_card_for_all_shows_the_bots_numbers_of_the_all_fenced_map():
    layout = LAYOUTS["two-regions"]()

    def play(layouts):  # only the all-fenced map is fair
        return [(0, FAIR if both(layout, lay) else UNFAIR) for lay in layouts]

    every = all_cards(layout, playtest=UNFAIR, play=play)["options"][0]
    assert every["id"] == ALL_ID
    assert every["normal"]["a_win_rate"] == FAIR["normal"]["a_win_rate"]
    assert 12 in every["fixes"]  # fair with both fences


def test_the_question_takes_a_card_for_all_and_three_single_ones(monkeypatch: pytest.MonkeyPatch):
    layout = LAYOUTS["two-regions"]()
    third = fences._Candidate(
        "a third", "2 m third opening", AddFence(a=(20.0, 8.0), b=(22.0, 8.0)), fences.REASON
    )
    real = fences._candidates
    monkeypatch.setattr(fences, "_candidates", lambda before: [*real(before), third])
    found = all_cards(layout)
    ask = openings_ask(found)
    assert [o["id"] for o in ask["options"]] == [ALL_ID, "fence_1", "fence_2", "fence_3"]
    every, *singles = ask["options"]
    assert every["actions"] == [s["actions"][0] for s in singles] and every["cost"] == 9.0
    assert len({str(o["after"]) for o in ask["options"]}) == 4
    with pytest.raises(ValidationError):
        openings_ask({**found, "options": [*found["options"], found["options"][1]]})


def both(before: Layout, layout: Layout) -> bool:
    """The map with both of two-regions' fences."""
    return len(layout.covers) - len(before.covers) == 2
