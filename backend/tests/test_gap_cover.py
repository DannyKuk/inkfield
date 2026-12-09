"""Round 3's gap-filling covers: the case table, and the round playing them before the agent."""

import json
from math import cos, radians, sin
from pathlib import Path
from typing import Any

import pytest

from app.agent import fix_stage
from app.agent.fix_contract import fix_round_ask
from app.fixes import rank as rank_module
from app.fixes import round as round_module
from app.fixes.actions import ActionRefused, AddCover, MoveCover, apply_actions, removed_covers
from app.fixes.gap_cover import fillers
from app.fixes.lines import with_lines
from app.fixes.outcome import outcome_from_rules
from app.fixes.round import run_fix_round
from app.fixes.validate import _check_overlaps, _cover_shapes, validated
from app.layout import Layout
from app.llm.cost import CostCallback
from app.rules.base import check
from tests.rule9_cases import CASES as RULE9_CASES
from tests.test_fix_answer import answer, proposal
from tests.test_fix_propose import FakeLuna, said
from tests.test_fix_round import ROUNDS, base, cfg, current, with_share  # noqa: F401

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


def test_rule_9_names_cover_as_a_fix_in_every_round_and_in_its_own_text(current):  # noqa: F811
    rules = check(LIVE)
    rule_9 = next(r for r in rules if r.id == 9)
    assert rule_9.explanation.endswith("or close it with cover or a wall.")
    for done in (0, 2, 3):
        assert (
            "or close it with cover or a wall" in outcome_from_rules(rules, current, done).message
        )


RETEST_3 = rank_module.SEED + 3 * rank_module._SEED_STEP + rank_module._RETEST_OFFSET


@pytest.fixture
def bots3(base, monkeypatch):  # noqa: F811
    """The bots, faked for round 3: `score[0](layout)` gives (failing must rules, team A's share)
    on the first play, `score[1]` (if set) on the re-test."""
    score: list[Any] = [lambda layout: (1, 0.6), None]
    plays: list[Layout] = []

    def play(layout_json, rounds, seed, failing=None):
        layout = Layout.model_validate_json(layout_json)
        plays.append(layout)
        scored = score[1] if seed == RETEST_3 and score[1] else score[0]
        failing, share = scored(layout)
        return failing, with_share(base, share)

    monkeypatch.setattr(rank_module, "_play", play)
    return score, plays


def round3(cfg, current, script, layout=LIVE):  # noqa: F811
    fake = FakeLuna(script=script)
    out = run_fix_round(
        "run-1",
        3,
        layout.model_dump(mode="json"),
        {"passed": False, "rules": [r.to_dict() for r in check(layout)]},
        current,
        settings=cfg,
        llm_for=lambda ledger: fake.model_copy(update={"callbacks": [CostCallback(ledger)]}),
        rounds_per_side=ROUNDS,
        workers=1,
    )
    fix_round_ask(3, out.found())
    return out, fake


def has_filler(layout: Layout) -> bool:
    return len(layout.covers) == len(LIVE.covers) + 1


def request(fake: FakeLuna, call: int) -> str:
    return fake.seen[call][1][1].content


MOVE = answer(
    proposal({"action": "move_cover", "index": 2, "by": {"x": 0.0, "y": -1.2}}, ids=[9]),
)


def test_a_filler_that_meets_the_goal_saves_the_agents_calls(cfg, current, bots3):  # noqa: F811
    score, plays = bots3
    score[0] = lambda layout: (0, 0.5) if has_filler(layout) else (1, 0.6)
    out, fake = round3(cfg, current, [])
    assert fake.seen == [] and out.calls == [] and out.goal_met
    assert len(plays) == 2  # one play and its re-test: no variants
    (card,) = out.options
    assert card["label"] == "Add a low cover 0.5 x 2.2 m, 5.3 m from X"


def test_a_filler_whose_retest_misses_hands_the_round_to_the_agent(cfg, current, bots3):  # noqa: F811
    score, _ = bots3
    score[0] = lambda layout: (0, 0.5) if has_filler(layout) else (1, 0.6)
    score[1] = lambda layout: (0, 0.7) if has_filler(layout) else (1, 0.6)  # far off: no card
    out, fake = round3(cfg, current, [said(MOVE), said(MOVE)])
    assert len(fake.seen) == 2 and not out.goal_met
    assert out.options == [] and out.problem == "no_safe_change"


def test_the_agent_is_called_when_the_filler_falls_short_and_never_hears_of_it(
    cfg,  # noqa: F811
    current,  # noqa: F811
    bots3,
):
    score, _ = bots3
    score[0] = lambda layout: (0, 0.62) if has_filler(layout) else (1, 0.6)
    out, fake = round3(cfg, current, [said(MOVE), said(MOVE)])
    assert len(fake.seen) == 2
    assert "Earlier proposals" not in request(fake, 1)  # the agent's own move was refused
    assert [c["label"][:24] for c in out.options] == ["Add a low cover 0.5 x 2."]


def test_unreadable_answers_after_the_fillers_fell_short_can_be_tried_again(
    cfg,  # noqa: F811
    current,  # noqa: F811
    bots3,
):
    score, plays = bots3
    score[0] = lambda layout: (1, 0.6)  # the filler fixes nothing the bots count
    out, fake = round3(cfg, current, [said("not json"), said("not json")])
    assert len(fake.seen) == 2 and len(plays) == 2  # the filler: its play and its re-test
    assert out.options == [] and out.problem == "failed"


def test_a_refused_filler_never_reaches_the_agent(cfg, current, bots3, monkeypatch):  # noqa: F811
    """Both doors filled cut spawn B off X: the round refuses that proposal and plays the two
    singles, and the agent's requests and the refusals are what they are without fillers."""
    layout = next(c for c in RULE9_CASES if c.id == "crate-in-door").layout()
    one, two, both = fillers(layout, check(layout))
    with pytest.raises(ActionRefused, match="can't walk to X"):
        validated(layout, 3, both)
    _, plays = bots3
    out, fake = round3(cfg, current, [said(MOVE), said(MOVE)], layout)
    assert len(plays) == 2 + 2  # the singles, each played and re-tested; the pair never
    monkeypatch.setattr(round_module, "fillers", lambda *a, **k: [])
    bare, alone = round3(cfg, current, [said(MOVE), said(MOVE)], layout)
    assert [request(fake, k) for k in (0, 1)] == [request(alone, k) for k in (0, 1)]
    assert out.refusals == bare.refusals


def test_two_gaps_play_three_exact_proposals_and_keep_every_card(cfg, current, bots3):  # noqa: F811
    layout = room(WALL, [box(28.5, 27.7, 31.5, 33.3)])
    n = len(layout.covers)
    score, plays = bots3

    def scored(lay: Layout) -> tuple[int, float]:
        if len(lay.covers) == n + 2:
            return 0, 0.5
        if len(lay.covers) == n + 1:  # the singles play a little apart, so neither merges
            return 1, 0.5 if lay.covers[-1].points[0][1] > 30 else 0.52
        return 1, 0.6

    score[0] = scored
    out, fake = round3(cfg, current, [], layout)
    assert fake.seen == [] and out.goal_met
    assert len(plays) == 6  # three proposals, no variants, each re-tested
    labels = [c["label"] for c in out.options]
    assert len(labels) == 3 and labels[0].count("low cover") == 2  # both: the one fixing rule 9
    assert all(label.count("low cover") == 1 for label in labels[1:])


def test_a_large_map_gets_no_fillers(cfg, current, bots3, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(rank_module.BotRound, "large_map", property(lambda self: True))
    monkeypatch.setattr(round_module, "fillers", lambda *a, **k: asked.append(a) or [])
    out, fake = round3(cfg, current, [said(MOVE), said(MOVE)])
    assert asked == [] and len(fake.seen) == 2


def test_the_stage_hands_on_a_round_with_no_agent_call(cfg, current, bots3, monkeypatch):  # noqa: F811
    score, _ = bots3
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


CRATE = answer(
    proposal(
        {
            "action": "add_cover",
            "points": None,
            "centre": {"x": 20, "y": 30},
            "size": {"width": 1, "depth": 1},
            "height": "low",
            "index": None,
            "by": None,
            "factor": None,
        },
        ids=[12],
    )
)


def test_fillers_dropped_by_their_retest_are_not_retested_again(cfg, current, bots3):  # noqa: F811
    """The agent's crate gets a re-test place and a card; each filler is re-tested only once."""
    layout = room(WALL, [box(28.5, 27.7, 31.5, 33.3)])
    n = len(layout.covers)

    def agents(lay: Layout) -> bool:
        return any(
            abs(c.points[0][0] - 19.5) < 2 and abs(c.points[0][1] - 29.5) < 2
            for c in lay.covers[n:]
        )

    score, plays = bots3
    score[0] = lambda lay: (1, 0.52) if agents(lay) else (0, 0.5)
    score[1] = lambda lay: (1, 0.52) if agents(lay) else (5, 0.7)  # worse than the map now
    out, fake = round3(cfg, current, [said(CRATE), said(CRATE)], layout)
    assert len(fake.seen) == 2 and not out.goal_met
    assert len([p for p in plays if len(p.covers) > n and not agents(p)]) == 3 + 3
    (card,) = out.options
    assert card["label"].startswith("Add a low cover 1 x 1 m, ")


def test_a_filler_reaching_past_the_touch_is_still_offered_and_played():
    """The bend's filler runs 0.34 m into a wall: code's own proposal skips the overlap rule."""
    layout = next(c for c in RULE9_CASES if c.id == "bend-30").layout()
    (proposal_,) = fillers(layout, check(layout))
    changed = apply_actions(layout, 3, proposal_)
    shapes = _cover_shapes(layout, changed, removed_covers(proposal_))
    with pytest.raises(ActionRefused, match="overlaps wall 5 by 0.34 m"):
        _check_overlaps(layout, changed, shapes)
    with pytest.raises(ActionRefused, match="overlaps wall 5"):
        validated(layout, 3, proposal_)


def test_the_rank_round_plays_that_filler_as_given_and_refuses_the_agents_copy(
    base,  # noqa: F811
    bots3,  # noqa: F811
):
    layout = next(c for c in RULE9_CASES if c.id == "bend-30").layout()
    (proposal_,) = fillers(layout, check(layout))
    _, plays = bots3
    with rank_module.BotRound(layout, 3, base, workers=1) as bots:
        assert bots.test([proposal_], exact=True) == [None]
        assert len(plays) == 1
        (refused,) = bots.test([proposal_])
    assert "overlaps wall 5 by 0.34 m" in refused
