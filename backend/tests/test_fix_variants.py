import json
from pathlib import Path

from app.fixes.actions import parse_actions
from app.fixes.variants import candidates, variants
from app.layout import Layout

PAPER = Layout.model_validate(
    json.loads((Path(__file__).parent / "fixtures" / "paper-sketch.layout.json").read_text())
)
OPEN = Layout.model_validate(
    {
        "version": 1,
        "size_m": [60.0, 40.0],
        "walls": [{"a": [20.0, 30.0], "b": [40.0, 30.0]}],
        "covers": [{"points": [[27, 17], [33, 17], [33, 23], [27, 23]], "height": "low"}],
        "markers": {"spawn_a": [5.0, 20.0], "spawn_b": [55.0, 20.0], "objective": [30.0, 10.0]},
    }
)


def move_b(to):
    return {"action": "move_spawn", "spawn": "b", "to": to}


def found(layout, round_no, *raw, **kw):
    return variants(layout, round_no, parse_actions(round_no, list(raw)), **kw)


def test_a_moved_point_varies_in_x_then_y():
    actions = parse_actions(1, [move_b([52.7, 18.7])])
    assert [c[0].to for c in candidates(actions)] == [
        (53.7, 18.7),
        (51.7, 18.7),
        (52.7, 19.7),
        (52.7, 17.7),
    ]


def test_a_variant_that_validation_refuses_is_dropped():
    # +x is refused for cover 1 (under 2 m) and -x for wall 9 (1.56 m).
    played = [v[0].to for v, *_ in found(PAPER, 1, move_b([52.7, 18.7]))]
    assert played == [(52.7, 19.7), (52.7, 17.7)]


def test_a_variant_that_restores_the_drawn_layout_is_dropped():
    # -x from 1 m right of B's drawn spot is the drawn spot itself.
    versions = found(OPEN, 1, move_b([54.0, 20.0]))
    assert versions
    assert all(v[0].to != (55.0, 20.0) for v, *_ in versions)
    move = {"action": "move_cover", "index": 0, "by": [1.0, 0.0]}
    assert all(v[0].by != (0.0, 0.0) for v, *_ in found(OPEN, 3, move))
    resize = {"action": "resize_cover", "index": 0, "factor": 1.25}
    assert [v[0].factor for v, *_ in found(OPEN, 3, resize)] == [1.5]


def test_same_input_gives_the_same_list():
    first = found(PAPER, 1, move_b([52.7, 18.7]))
    second = found(PAPER, 1, move_b([52.7, 18.7]))
    assert [[a.model_dump() for a in v] for v, *_ in first] == [
        [a.model_dump() for a in v] for v, *_ in second
    ]


def test_the_number_is_capped():
    assert len(found(OPEN, 1, move_b([50.0, 20.0]), max_variants=2)) == 2
    assert len(found(OPEN, 1, move_b([50.0, 20.0]))) == 4
    assert found(OPEN, 1, move_b([50.0, 20.0]), max_variants=0) == []


def test_resize_factor_outside_its_limits_is_dropped():
    # 1.4 x 1.2 = 1.68 is over the 1.5 limit; 1.4 x 0.8 is kept.
    raw = {"action": "resize_cover", "index": 0, "factor": 1.4}
    assert [c[0].factor for c in candidates(parse_actions(3, [raw]))] == [1.12]
    raw = {"action": "resize_cover", "index": 0, "factor": 0.6}
    assert [c[0].factor for c in candidates(parse_actions(3, [raw]))] == [1.2 * 0.6]


def test_add_cover_is_scaled_around_its_centre_then_moved():
    raw = {
        "action": "add_cover",
        "centre": [10.0, 10.0],
        "size": [2.0, 2.0],
        "height": "low",
    }
    found_c = candidates(parse_actions(3, [raw]))
    assert len(found_c) == 6
    assert found_c[0][0].points[0] == (9.2, 9.2)
    assert found_c[1][0].points[0] == (8.8, 8.8)
    assert found_c[2][0].points[0] == (10.0, 9.0)


def test_only_the_first_varyable_action_varies():
    raw = [
        {"action": "set_cover_height", "index": 0, "height": "full"},
        {"action": "resize_cover", "index": 0, "factor": 1.0},
    ]
    versions = candidates(parse_actions(3, raw))
    assert [v[1].factor for v in versions] == [0.8, 1.2]
    assert all(v[0].height == "full" for v in versions)


def test_wall_ends_move_along_the_wall():
    raw = {"action": "add_wall", "a": [10.0, 10.0], "b": [20.0, 10.0]}
    ends = [(c[0].a, c[0].b) for c in candidates(parse_actions(4, [raw]))]
    assert ends == [
        ((10.0, 10.0), (21.0, 10.0)),
        ((10.0, 10.0), (19.0, 10.0)),
        ((9.0, 10.0), (20.0, 10.0)),
        ((11.0, 10.0), (20.0, 10.0)),
    ]


def test_actions_without_a_size_or_place_have_no_variants():
    assert found(OPEN, 4, {"action": "remove_wall", "index": 0}) == []
