"""Round 3's gap-filling covers: the case table, and the round playing them before the agent."""

import json
from math import cos, radians, sin
from pathlib import Path

import pytest

from app.agent import fix_stage
from app.agent.fix_contract import fix_round_ask
from app.fixes.actions import ActionRefused, AddCover, MoveCover
from app.fixes.gap_cover import fillers
from app.fixes.lines import with_lines
from app.fixes.outcome import outcome_from_rules
from app.fixes.round import run_fix_round
from app.fixes.validate import validated
from app.layout import Layout
from app.llm.cost import CostCallback
from app.rules.base import check
from tests.test_fix_answer import answer, proposal
from tests.test_fix_propose import FakeLuna, said
from tests.test_fix_round import ROUNDS, base, bots, cfg, current  # noqa: F401

LIVE = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "gap-cover-live.layout.json").read_text())
)
OUTER = [((5, 5), (55, 5)), ((55, 5), (55, 35)), ((55, 35), (5, 35)), ((5, 35), (5, 5))]
WALL = [((30, 12), (30, 26))]  # with a 6.6 m way round above it
DOOR = [((30, 12), (30, 19)), ((30, 20.9), (30, 26))]  # a 1.5 m door in it


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def turned(cx, cy, size, deg):
    c, s, h = cos(radians(deg)), sin(radians(deg)), size / 2
    corners = ((-h, -h), (h, -h), (h, h), (-h, h))
    return [(round(cx + x * c - y * s, 3), round(cy + x * s + y * c, 3)) for x, y in corners]


def room(walls, covers, a=(10, 20), b=(50, 20), x=(42, 10), outer=OUTER) -> Layout:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [60, 40],
            "walls": [{"a": p, "b": q} for p, q in [*outer, *walls]],
            "covers": [{"points": c, "height": "low"} for c in covers],
            "markers": {"spawn_a": a, "spawn_b": b, "objective": x},
        }
    )


def passage_count(layout: Layout) -> int:
    return int(next(r for r in check(layout) if r.id == 9).value or 0)


def filled(layout: Layout) -> list[list[list[tuple[float, float]]]]:
    return [[list(map(tuple, c.points)) for c in p] for p in fillers(layout, check(layout))]


def after(layout: Layout, covers: list[AddCover]) -> Layout:
    return validated(layout, 3, covers)[0]


# (row, map, the filler of each proposal, or none)
CASES = [
    ("1 live", LIVE, [[box(45.9, 35.2, 46.4, 37.4)]]),
    ("2 cover to wall end", room(WALL, [box(28.5, 27.7, 31.5, 35)]), [[box(29.6, 26, 30.1, 27.9)]]),
    ("3 6 m lane", room(WALL, [box(31.7, 16, 33.7, 22)]), [[box(29.9, 16, 32, 22)]]),
    ("4 9 m lane", room(WALL, [box(31.7, 13, 33.7, 22)]), []),
    (
        "5 two covers",
        room(WALL, [box(15, 14, 19, 16), box(15, 17.3, 19, 19.3)]),
        [[box(15, 15.7, 19, 17.6)]],
    ),
    ("7 door", room(DOOR, []), [[box(29.6, 19, 30.1, 20.9)]]),
    ("8 only way", room([((30, 5), (30, 19)), ((30, 20.9), (30, 35))], []), []),
    ("9 near X", room(WALL, [box(28.5, 27.7, 31.5, 35)], x=(33, 25)), []),
    (
        "10 near spawn A",
        room(WALL, [box(28.5, 27.7, 31.5, 35)], a=(25.7, 26.5)),
        [[box(29.9, 26, 30.4, 27.9)]],
    ),
]


@pytest.mark.parametrize(("row", "layout", "expected"), CASES, ids=[c[0] for c in CASES])
def test_the_case_table(row, layout, expected):
    assert passage_count(layout) == 1
    assert filled(layout) == expected
    for proposal_ in fillers(layout, check(layout)):
        assert passage_count(after(layout, proposal_)) == 0


def test_the_live_map_gets_a_plug_where_moving_the_cover_was_refused():
    """The agent's moves of the cover beside the gap break keep-out; the plug doesn't."""
    for by in ((0.0, -1.2), (0.5, 0.0)):
        with pytest.raises(ActionRefused, match="changed cover 2 is .* m from X"):
            validated(LIVE, 3, [MoveCover(action="move_cover", index=2, by=by)])
    (plug,) = fillers(LIVE, check(LIVE))[0]
    rules = validated(LIVE, 3, [plug])[1]
    assert [r.id for r in rules if r.kind == "must" and not r.passed] == []
    # the whole stretch, toward X, would be refused
    with pytest.raises(ActionRefused, match="3.48 m from X"):
        validated(
            LIVE,
            3,
            [AddCover(action="add_cover", points=box(44.7, 35.2, 46.3, 37.4), height="low")],
        )


def test_a_turned_gap_gets_a_turned_plug():
    layout = room(WALL, [turned(31.5, 29.5, 2.5, 30)])
    ((plug,),) = fillers(layout, check(layout))
    xs = sorted(p[0] for p in plug.points)
    assert len(set(xs)) == 4  # not square to the axes
    assert passage_count(after(layout, [plug])) == 0


def test_the_only_way_to_x_is_refused():
    layout = room([((30, 5), (30, 19)), ((30, 20.9), (30, 35))], [])
    plug = AddCover(action="add_cover", points=box(29.6, 19, 30.1, 20.9), height="low")
    with pytest.raises(ActionRefused, match="can't walk to X"):
        validated(layout, 3, [plug])


def test_two_gaps_get_one_each_and_one_with_both():
    layout = room(WALL, [box(28.5, 27.7, 31.5, 33.3)])
    assert passage_count(layout) == 2
    one, two, both = fillers(layout, check(layout))
    assert [passage_count(after(layout, p)) for p in (one, two, both)] == [1, 1, 0]
    assert both == [*one, *two]


def test_an_open_edge_lane_is_filled_to_the_barrier_line():
    u_shape = [((5, 5), (5, 35)), ((5, 35), (55, 35)), ((55, 35), (55, 5))]
    layout = room(WALL, [box(20, 6.9, 26, 8.9)], outer=u_shape)
    assert passage_count(layout) == 1
    ((cover,),) = fillers(layout, check(layout))
    assert passage_count(after(layout, [cover])) == 0


def test_no_filler_when_rule_9_passes():
    layout = room(WALL, [])
    assert passage_count(layout) == 0 and fillers(layout, check(layout)) == []


def test_round_3_says_cover_can_close_the_gap_and_round_4_says_a_wall(current):  # noqa: F811
    rules = check(LIVE)
    three = outcome_from_rules(rules, current, 2).message
    four = outcome_from_rules(rules, current, 3).message
    assert "or close it with cover or a wall" in three
    assert "or close it with a wall" in four and "cover or a wall" not in four
    assert next(r for r in rules if r.id == 9).explanation.endswith("or close it with a wall.")


def live_round(cfg, current, script):  # noqa: F811
    fake = FakeLuna(script=script)
    out = run_fix_round(
        "run-1",
        3,
        LIVE.model_dump(mode="json"),
        {"passed": False, "rules": [r.to_dict() for r in check(LIVE)]},
        current,
        settings=cfg,
        llm_for=lambda ledger: fake.model_copy(update={"callbacks": [CostCallback(ledger)]}),
        rounds_per_side=ROUNDS,
        workers=1,
    )
    return out, fake


def has_filler(layout: Layout) -> bool:
    return len(layout.covers) == len(LIVE.covers) + 1


def test_a_filler_that_meets_the_goal_saves_the_agents_calls(cfg, current, bots):  # noqa: F811
    score, plays = bots
    score[0] = lambda layout: (0, 0.5) if has_filler(layout) else (1, 0.6)
    out, fake = live_round(cfg, current, [])
    assert fake.seen == [] and out.calls == [] and out.goal_met
    assert len(plays) == 2  # one play and its re-test: no variants
    (card,) = out.options
    assert card["label"] == "Add a low cover 0.5 x 2.2 m at (46.1, 36.3), 5.3 m from X"


MOVE = answer(
    proposal({"action": "move_cover", "index": 2, "by": {"x": 0.0, "y": -1.2}}, ids=[9]),
)


def test_the_agent_is_called_when_the_filler_falls_short_and_never_hears_of_it(
    cfg,  # noqa: F811
    current,  # noqa: F811
    bots,  # noqa: F811
):
    score, _ = bots
    score[0] = lambda layout: (0, 0.62) if has_filler(layout) else (1, 0.6)
    out, fake = live_round(cfg, current, [said(MOVE), said(MOVE)])
    assert len(fake.seen) == 2
    second = fake.seen[1][1][1].content
    assert "Earlier proposals" not in second  # the agent's own move was refused, not played
    assert all("add_cover" not in r for r in out.refusals)
    assert [c["label"][:24] for c in out.options] == ["Add a low cover 0.5 x 2."]


def test_a_large_map_offers_the_first_placement_unchecked():
    layout = room(WALL, [box(31.7, 16, 33.7, 22)])  # a lane: its plugs leave rule 9 failing
    ((plug,),) = fillers(layout, check(layout), first_only=True)
    assert plug.points == [(30.0, 15.9), (31.9, 15.9), (31.9, 16.4), (30.0, 16.4)]


def test_the_stage_hands_on_a_round_with_no_agent_call(cfg, current, bots, monkeypatch):  # noqa: F811
    score, _ = bots
    score[0] = lambda layout: (0, 0.5) if has_filler(layout) else (1, 0.6)

    def no_agent(ledger):
        raise AssertionError("the agent is not asked when a filler meets the goal")

    monkeypatch.setattr(fix_stage, "luna", lambda settings: no_agent)
    monkeypatch.setattr(fix_stage, "BOT_ROUNDS_PER_SIDE", ROUNDS)
    monkeypatch.setattr(fix_stage, "WORKERS", 1)
    report = {"passed": False, "rules": [r.to_dict() for r in check(LIVE)]}
    layout = LIVE.model_dump(mode="json")
    found, cost = fix_stage.propose_round(
        "run-1", 3, layout, report, current, 0, lambda event: None, cfg
    )
    assert cost == 0 and found["problem"] is None and len(found["options"]) == 1
    fix_round_ask(3, found)
    shown = with_lines(found, layout, report, current)
    assert shown["options"][0]["label"].startswith("Add a low cover 0.5 x 2.2 m")
