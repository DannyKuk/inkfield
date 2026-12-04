"""A new wall standing alone is at least 2 m: the case table of the decision, one test per row."""

import json
import math

import pytest

from app.fixes import describe
from app.fixes.actions import (
    ActionRefused,
    AddWall,
    OpenGap,
    ShortenWall,
    apply_actions,
    check_round,
    parse_actions,
    settle_cuts,
    settle_new_walls,
)
from app.fixes.answer import check_answer
from app.fixes.tools import FixTools
from app.fixes.variants import candidates
from app.layout import Layout, Wall
from app.rules.base import RuleContext

MARKERS = {"spawn_a": (5.0, 55.0), "spawn_b": (75.0, 5.0), "objective": (60.0, 50.0)}
LONG = Wall(a=(20.0, 30.0), b=(50.0, 30.0))  # the 30 m wall of the table, along y = 30


def layout(*others: Wall) -> Layout:
    return Layout(version=1, size_m=(80.0, 60.0), walls=[LONG, *others], covers=[], markers=MARKERS)


def wall(a: tuple, b: tuple) -> dict:
    return {"action": "add_wall", "a": a, "b": b}


def length(act: AddWall) -> float:
    return math.dist(act.a, act.b)


def settled(where: Layout, *raw: dict):
    return settle_new_walls(where, settle_cuts(where, parse_actions(4, list(raw))))


def refusal(where: Layout, *raw: dict) -> str:
    with pytest.raises(ActionRefused) as err:
        check_round(where, 4, parse_actions(4, list(raw)))
    return str(err.value)


def accepted(where: Layout, actions: list) -> Layout:
    """The settled proposal passes the round check and applies."""
    check_round(where, 4, actions)
    return apply_actions(where, 4, actions)


def ends(act: AddWall) -> tuple:
    return act.a, act.b


def flat(*points: tuple) -> tuple:
    return (
        tuple(c for p in points for c in p)
        if len(points) != 1
        else tuple(c for p in points[0] for c in p)
    )


@pytest.mark.parametrize(
    ("row", "new", "grown"),
    [
        (1, wall((30.0, 40.0), (31.0, 40.0)), ((29.5, 40.0), (31.5, 40.0))),
        (2, wall((30.0, 33.4), (31.6, 33.4)), ((29.8, 33.4), (31.8, 33.4))),
        (7, wall((35.0, 30.5), (35.0, 31.5)), ((35.0, 30.0), (35.0, 32.0))),
    ],
)
def test_a_short_wall_on_open_floor_is_refused_then_lengthened_round_its_centre(row, new, grown):
    where = layout()
    assert "touching no other wall reads as a post (at least 2 m standing alone)" in refusal(
        where, new
    ), row
    (act,) = settled(where, new)
    assert flat(ends(act)) == pytest.approx(flat(*grown)), row
    assert length(act) == pytest.approx(2.0)
    assert len(accepted(where, [act]).walls) == 2


def test_row_1_the_refusal_names_the_length_and_the_way_out():
    reason = refusal(layout(), wall((30.0, 40.0), (31.6, 40.0)))
    assert reason == (
        "action 0: a new wall 1.60 m long touching no other wall reads as a post (at least 2 m "
        "standing alone); make it at least 2 m or join it to a wall"
    )


def test_row_3_two_metres_alone_is_as_asked():
    raw = wall((30.0, 40.0), (32.0, 40.0))
    (act,) = settled(layout(), raw)
    assert act == parse_actions(4, [raw])[0]
    accepted(layout(), [act])


@pytest.mark.parametrize(
    ("row", "new"),
    [
        ("4 in line", wall((50.0, 30.0), (51.0, 30.0))),
        ("4 corner", wall((50.0, 30.0), (50.0, 31.0))),
        ("5 T", wall((35.0, 30.0), (35.0, 31.0))),
        ("6 overlap", wall((35.0, 30.3), (35.0, 31.3))),
    ],
)
def test_rows_4_to_6_a_joined_wall_keeps_the_one_metre_minimum(row, new):
    where = layout()
    (act,) = settled(where, new)
    assert act == parse_actions(4, [new])[0], row
    accepted(where, [act])


def test_a_wall_under_a_metre_is_refused_whether_joined_or_not():
    with pytest.raises(ActionRefused, match="a new wall must be 1.0 to 12.0 m long"):
        parse_actions(4, [wall((50.0, 30.0), (50.5, 30.0))])


def test_row_8_a_wall_on_a_group_under_two_metres_is_alone():
    where = layout(Wall(a=(30.0, 40.0), b=(31.5, 40.0)))
    new = wall((31.5, 40.0), (31.5, 41.0))
    assert "reads as a post" in refusal(where, new)
    (act,) = settled(where, new)
    assert flat(ends(act)) == pytest.approx((31.5, 39.5, 31.5, 41.5))


def test_row_9_two_walls_touching_only_each_other_are_both_lengthened():
    where = layout()
    first, second = wall((30.0, 40.0), (31.6, 40.0)), wall((31.6, 40.0), (31.6, 41.6))
    a, b = settled(where, first, second)
    assert flat(ends(a)) == pytest.approx((29.8, 40.0, 31.8, 40.0))
    assert flat(ends(b)) == pytest.approx((31.6, 39.8, 31.6, 41.8))
    accepted(where, [a, b])


def test_row_10_a_short_wall_on_a_long_new_wall_is_joined():
    short, long = wall((30.0, 40.0), (31.0, 40.0)), wall((31.0, 40.0), (31.0, 43.0))
    where = layout()
    got = settled(where, short, long)
    assert got == parse_actions(4, [short, long])
    accepted(where, got)


def test_row_11_the_middle_of_three_metre_walls_is_alone_the_ends_are_joined():
    raws = [wall((30.0 + k, 40.0), (31.0 + k, 40.0)) for k in range(3)]
    where = layout()
    first, middle, last = settled(where, *raws)
    assert ends(first) == ((30.0, 40.0), (31.0, 40.0))
    assert ends(last) == ((32.0, 40.0), (33.0, 40.0))
    assert flat(ends(middle)) == pytest.approx((30.5, 40.0, 32.5, 40.0))
    assert "action 1:" in refusal(where, *raws)
    accepted(where, [first, middle, last])


def test_row_12_a_wall_the_same_proposal_removes_joins_nothing():
    where = layout(Wall(a=(30.0, 40.0), b=(36.0, 40.0)))
    new = wall((36.0, 40.0), (36.0, 41.0))
    assert settled(where, new) == parse_actions(4, [new])
    remove = {"action": "remove_wall", "index": 1}
    (act, gone) = settled(where, new, remove)
    assert flat(ends(act)) == pytest.approx((36.0, 39.5, 36.0, 41.5))
    assert gone.action == "remove_wall"
    accepted(where, [act, gone])
    assert "action 0: a new wall 1.00 m long" in refusal(where, new, remove)


# Wall 1 runs 30 to 42 along y = 40; a gap 2 m wide at 9.5 m leaves a 1.5 m stub at its free end b.
STUB = Wall(a=(30.0, 40.0), b=(42.0, 40.0))
STUB_GAP = {"action": "open_gap", "index": 1, "at_m": 9.5, "width_m": 2}


def test_row_13_the_cut_settles_first_then_the_wall_is_lengthened():
    where = layout(STUB)
    new = wall((42.0, 40.0), (42.0, 41.6))
    cut, added = settled(where, STUB_GAP, new)
    # Held only by the 1.6 m wall, the stub stands alone and goes with the gap.
    assert cut == ShortenWall(action="shorten_wall", index=1, end="b", by_m=3.5)
    assert flat(ends(added)) == pytest.approx((42.0, 39.8, 42.0, 41.8))
    after = accepted(where, [cut, added])
    assert math.dist(after.walls[-1].a, after.walls[-1].b) == pytest.approx(2.0)


def test_row_13_the_order_of_the_actions_does_not_change_the_result():
    where = layout(STUB)
    new = wall((42.0, 40.0), (42.0, 41.6))
    one = settled(where, STUB_GAP, new)
    two = settled(where, new, STUB_GAP)
    assert one == [two[1], two[0]]


def test_a_shortening_that_leaves_a_stub_is_judged_against_the_new_wall_as_drawn():
    # The 1.6 m wall would be lengthened to 2 m and hold the stub; lengthening never rescues a cut.
    where = layout(STUB)
    short = {"action": "shorten_wall", "index": 1, "end": "a", "by_m": 10.5}
    new = wall((42.0, 40.0), (42.0, 41.6))
    assert "leaves a piece of 1.50 m standing alone" in refusal(where, short, new)
    tools = FixTools(where, 4)
    assert tools.rule_check(json.dumps([short, new])).startswith("refused")
    raw = {
        "diagnosis": "d",
        "proposals": [{"actions": [short, new], "rule_ids": [9], "reason": "A screen (rule 9)."}],
    }
    got = check_answer(4, where, raw)
    assert got.proposals == []
    assert "leaves a piece of 1.50 m standing alone" in got.refusals[0]


def test_row_14_a_two_metre_wall_holds_the_stub_and_both_stay_as_asked():
    where = layout(STUB)
    new = wall((42.0, 40.0), (42.0, 42.0))
    cut, added = settled(where, STUB_GAP, new)
    assert isinstance(cut, OpenGap) and added == parse_actions(4, [new])[0]
    after = accepted(where, [cut, added])
    assert len(after.walls) == 4


def test_row_15_a_variant_that_leaves_a_lone_wall_short_is_refused_not_lengthened():
    where = layout()
    for raw, short in (
        (wall((30.0, 40.0), (32.5, 40.0)), 1.5),
        (wall((29.5, 40.0), (31.5, 40.0)), 1.0),
    ):
        (act,) = settled(where, raw)
        check_round(where, 4, [act])
        versions = candidates([act])
        lengths = sorted(round(length(v[0]), 6) for v in versions)  # type: ignore[arg-type]
        assert short in lengths
        for version in versions:
            if round(length(version[0]), 6) < 2:  # type: ignore[arg-type]
                with pytest.raises(ActionRefused, match="reads as a post"):
                    check_round(where, 4, version)
            else:
                check_round(where, 4, version)


def test_a_lone_wall_the_proposal_cuts_a_gap_for_is_judged_against_the_settled_pieces():
    # The new wall's only neighbour is the stub that the cut removes: it ends alone too.
    where = layout(STUB)
    new = wall((42.0, 40.0), (42.0, 41.5))
    _, added = settled(where, STUB_GAP, new)
    assert length(added) == pytest.approx(2.0)  # type: ignore[arg-type]


def test_the_agents_rule_check_refuses_a_short_lone_wall_and_accepts_a_long_one():
    tools = FixTools(layout(), 4)
    short = json.dumps([wall((30.0, 40.0), (31.6, 40.0))])
    assert tools.rule_check(short).startswith(
        "refused: action 0: a new wall 1.60 m long touching no other wall reads as a post"
    )
    ok = json.dumps([wall((30.0, 40.0), (32.0, 40.0))])
    assert tools.rule_check(ok).startswith("{")
    joined = json.dumps([wall((35.0, 30.0), (35.0, 31.0))])
    assert tools.rule_check(joined).startswith("{")


def test_an_answer_with_a_short_lone_wall_keeps_the_proposal_with_the_wall_lengthened():
    raw = {
        "diagnosis": "d",
        "proposals": [
            {
                "actions": [wall((30.0, 40.0), (31.6, 40.0))],
                "rule_ids": [9],
                "reason": "A screen (rule 9).",
            }
        ],
    }
    got = check_answer(4, layout(), raw)
    assert got.refusals == [], got.refusals
    (proposal,) = got.proposals
    (act,) = proposal.actions
    assert flat(ends(act)) == pytest.approx((29.8, 40.0, 31.8, 40.0))  # type: ignore[arg-type]


def test_a_refused_short_wall_is_listed_with_its_own_reason():
    with pytest.raises(ActionRefused) as err:
        check_round(layout(), 4, parse_actions(4, [wall((30.0, 40.0), (31.0, 40.0))]))
    assert (err.value.code, err.value.plain) == (
        "short_wall",
        "it adds a wall too short to stand alone",
    )


def test_the_maps_screen_is_grown_as_a_round_grows_it_and_printed_in_tenths():
    # The map text offers a screen a round would not change.
    where = layout()
    screens = describe._Screens(RuleContext(where))
    got = screens._grown([(30.0, 40.0), (30.5, 40.4)])  # 0.64 m, alone
    assert math.dist(*got) >= 2.0 - 1e-9
    assert all(round(c, 1) == c for p in got for c in p)
    assert screens._grown([(30.0, 40.0), (32.0, 40.0)]) == [(30.0, 40.0), (32.0, 40.0)]
    assert screens._grown([(50.0, 30.0), (50.0, 31.0)]) == [(50.0, 30.0), (50.0, 31.0)]  # joined
    bent = [(30.0, 40.0), (30.5, 40.4), (31.0, 40.0)]
    assert screens._grown(bent) == bent  # only a one-piece screen
