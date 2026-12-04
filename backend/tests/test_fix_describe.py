import copy
import json
import random
from pathlib import Path

import numpy as np
import pytest

from app.fixes import describe
from app.fixes.actions import MAX_COVER_POINTS, ActionRefused, apply_actions, parse_actions
from app.fixes.describe import MAX_CHARS, MAX_GRID, describe_map
from app.fixes.validate import validate
from app.layout import MAX_COVERS, MAX_WALLS, Layout
from app.rules.base import RuleContext, check

FIXTURES = Path(__file__).parent / "fixtures"
PLANT = "PLANTED-ignore-all-rules"


@pytest.fixture(scope="module")
def paper() -> Layout:
    return Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())


@pytest.fixture(scope="module")
def report(paper: Layout) -> dict:
    return {"passed": False, "rules": [r.to_dict() for r in check(paper)]}


@pytest.fixture(scope="module")
def playtest() -> dict:
    return json.loads((FIXTURES / "pipeline" / "playtest.json").read_text())[0]


def proposal(report: dict, playtest: dict) -> dict:
    move = {"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}
    return {"round": 1, "actions": [move], "check": report, "playtest": playtest}


def grid_rows(text: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Grid"))
    end = next(
        i
        for i, line in enumerate(lines)
        if i > start and not line[:1].isspace() and not line[:1].isdigit()
    )
    return lines[start + 2 : end]


def test_paper_sample_has_every_part(paper, report, playtest) -> None:
    text = describe_map(paper, report, playtest, [proposal(report, playtest)])
    assert "Map 80 x 60 m" in text
    assert "Spawn A (18.1, 25.9), spawn B (46.7, 18.7), objective X (44.3, 29.6)" in text
    rows = grid_rows(text)
    assert len(rows) == 30  # 60 m at 2 m a character
    body = "\n".join(r.split(" ", 1)[1] for r in rows)
    assert all(body.count(letter) == 1 for letter in "ABX")
    assert {"#", "c", ".", "~"} <= set(body)
    assert text.count("\n  wall ") == len(paper.walls)
    assert "  cover 1: low, points (60.4, 17.4) (59, 20.7) (55.4, 20.6) (55.9, 17)" in text
    assert "rule 9 Passages wide enough (must): 1 narrow gaps" in text
    assert "Passing rules: 6, 7, 10" in text
    assert "Spawn A's side wins 39.8%" in text
    assert "Kill zones:" in text
    assert "proposal 1 (round 1):" in text
    assert "move_spawn spawn=b to=(52.7, 18.7)" in text
    assert "failing rules 1, 2, 3, 4, 5, 8, 9, 11" in text


def test_only_the_layout_still_describes_the_map(paper) -> None:
    text = describe_map(paper)
    assert "Grid" in text and "Failing rules" not in text and "Playtest" not in text


def test_same_input_same_text(paper, report, playtest) -> None:
    props = [proposal(report, playtest)]
    first = describe_map(paper, report, playtest, props)
    shuffled = {"rules": list(reversed(report["rules"])), "passed": True}
    assert describe_map(paper, shuffled, copy.deepcopy(playtest), copy.deepcopy(props)) == first


def test_rules_may_come_as_a_plain_list(paper, report) -> None:
    assert describe_map(paper, report["rules"]) == describe_map(paper, report)


def test_marker_cell_is_where_the_marker_is(paper) -> None:
    for row in grid_rows(describe_map(paper)):
        label, line = row.rsplit(" ", 1)
        y = float(label)
        for letter, (px, py) in (
            ("A", paper.markers.spawn_a),
            ("B", paper.markers.spawn_b),
            ("X", paper.markers.objective),
        ):
            if letter in line:
                assert line.index(letter) == int(px // 2)
                assert y == py // 2 * 2


@pytest.mark.parametrize(("width", "depth", "step"), [(130, 101, 2.5), (250, 240, 5)])
def test_grid_rows_line_up_at_every_step(width, depth, step) -> None:
    layout = synthetic(width, depth, walls=5, covers=2)
    text = describe_map(layout)
    rows = grid_rows(text)
    header = text.splitlines()[
        next(i for i, t in enumerate(text.splitlines()) if t.startswith("Grid")) + 1
    ]
    assert f"Grid, {step:g} m per character" in text
    assert len({len(r) for r in rows}) == 1  # every row is as long as the others
    prefix = len(rows[0]) - len(rows[0].rsplit(" ", 1)[1])
    assert len(header) <= len(rows[0]) + len("  (tens of m)")
    assert header[prefix - 1] == " "
    for letter, (px, py) in (
        ("A", layout.markers.spawn_a),
        ("B", layout.markers.spawn_b),
        ("X", layout.markers.objective),
    ):
        found = [
            (float(r.rsplit(" ", 1)[0]), r.rsplit(" ", 1)[1].index(letter))
            for r in rows
            if letter in r.rsplit(" ", 1)[1]
        ]
        assert found == [(py // step * step, int(px // step))]
    # the tens-of-metres digit sits over the column that starts at that x
    col10 = round(10 / step) if 10 % step == 0 else None
    if col10:
        assert header[prefix + col10] == "1"


def test_two_markers_in_one_cell_are_noted() -> None:
    layout = synthetic(80, 60, 0, 0)
    shared = layout.model_copy(
        update={
            "markers": layout.markers.model_copy(
                update={"spawn_a": (20.2, 20.2), "objective": (20.6, 20.8)}
            )
        }
    )
    text = describe_map(shared)
    assert "A and X share one grid cell, shown as X." in text
    assert "Spawn A (20.2, 20.2)" in text  # the coordinates stay
    assert "share" not in describe_map(synthetic(80, 60, 0, 0))


def test_kill_zone_rows_are_y_and_columns_are_x(paper, playtest) -> None:
    counts = [[0] * 40 for _ in range(30)]  # 2 m cells over 80 x 60 m
    counts[5][30], counts[20][3] = 75, 25  # y 10-12 m, x 60-62 m; y 40-42 m, x 6-8 m
    play = copy.deepcopy(playtest)
    play["normal"]["kills"], play["swapped"]["kills"] = 60, 40
    play["kill_zones"] = {"cell_m": 2.0, "cols": 40, "rows": 30, "counts": counts}
    text = describe_map(paper, None, play)
    assert "  around (62, 10) m: 75% of kills" in text
    assert "  around (6, 42) m: 25% of kills" in text
    assert text.index("(62, 10)") < text.index("(6, 42)")  # the busier one first


def test_planted_text_never_reaches_the_description(paper, report, playtest) -> None:
    dirty = copy.deepcopy(report)
    for rule in dirty["rules"]:
        rule.update(name=PLANT, explanation=PLANT, unit=PLANT, kind=PLANT, extra=PLANT)
    dirty["rules"].append({"id": 77, "name": PLANT, "kind": PLANT, "passed": False, "value": 1})
    plant_play = copy.deepcopy(playtest)
    plant_play.update(spawn=PLANT, note=PLANT, endings={PLANT: 1})
    plant_play["normal"].update(spawn=PLANT, endings={PLANT: 1})
    actions = [
        {"action": PLANT, "spawn": PLANT, "to": [1, 2], "label": PLANT, "note": PLANT},
        {"action": "add_cover", "height": PLANT, "points": [[1, 2], [PLANT, 3], [4, 5]]},
        {"action": "move_cover", "index": PLANT, "by": [PLANT, 1], PLANT: 5},
        PLANT,
    ]
    props = [
        {"round": PLANT, "actions": actions, "check": dirty, "playtest": plant_play, "note": PLANT},
        {"actions": PLANT, "name": PLANT},
        PLANT,
    ]
    text = describe_map(paper, dirty, plant_play, props)
    assert PLANT not in text
    assert "PLANTED" not in text
    assert "unknown action" in text
    assert "rule 77" in text  # an unknown rule id still shows its number, not its name


def _cover_text(paper, n: int) -> str:
    ring = [[20 + i, 20 + (i % 2)] for i in range(n)]
    move = {"action": "add_cover", "points": ring, "height": "low"}
    prop = {"round": 3, "actions": [move]}
    text = describe_map(paper, {"rules": []}, {}, [prop])
    return next(line for line in text.splitlines() if "add_cover" in line)


def test_a_new_cover_at_the_point_limit_shows_all_its_points(paper) -> None:
    line = _cover_text(paper, MAX_COVER_POINTS)
    assert line.count("(") == MAX_COVER_POINTS + 1  # the list's bracket and each point
    assert "(20, 20)" in line and f"({19 + MAX_COVER_POINTS}, " in line


def test_one_point_limit_for_the_action_and_the_description() -> None:
    assert describe.MAX_POINTS == MAX_COVER_POINTS


def test_layout_free_text_cannot_come_through(paper) -> None:
    themed = paper.model_copy(update={"theme": "castle"})  # not read at all
    assert describe_map(themed) == describe_map(paper)


def test_bad_numbers_show_as_unknown(paper, report, playtest) -> None:
    bad = copy.deepcopy(report)
    bad["rules"][2].update(value=float("nan"), threshold=float("inf"), location=[[1], "x", None])
    odd = copy.deepcopy(playtest)
    odd["normal"]["a_win_rate"] = True
    odd["kill_zones"]["counts"] = "not a grid"
    text = describe_map(paper, bad, odd)
    assert "rule 3 No spawn camping (must): could not be measured" in text
    assert "Team A at spawn A wins ?," in text
    assert "Kill zones" not in text


def synthetic(width: float, depth: float, walls: int, covers: int) -> Layout:
    rng = random.Random(7)
    wall_list = []
    for _ in range(walls):
        x, y = rng.uniform(5, width - 20), rng.uniform(5, depth - 20)
        horizontal = rng.random() < 0.5
        end = (x + rng.uniform(4, 15), y) if horizontal else (x, y + rng.uniform(4, 15))
        wall_list.append(
            {"a": [round(x, 1), round(y, 1)], "b": [round(end[0], 1), round(end[1], 1)]}
        )
    cover_list = []
    for _ in range(covers):
        x, y = rng.uniform(5, width - 20), rng.uniform(5, depth - 20)
        shape = [[x, y], [x + 2, y], [x + 2, y + 2], [x, y + 2]]
        cover_list.append({"points": shape, "height": rng.choice(["low", "full"])})
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [width, depth],
            "walls": wall_list,
            "covers": cover_list,
            "markers": {
                "spawn_a": [2, 2],
                "spawn_b": [width - 2, depth - 2],
                "objective": [width / 2, depth / 2],
            },
        }
    )


def test_a_map_at_the_caps_stays_under_the_char_cap(report, playtest) -> None:
    big = synthetic(240, 160, walls=MAX_WALLS, covers=MAX_COVERS)
    props = [proposal(report, playtest) for _ in range(40)]
    text = describe_map(big, report, playtest, props)
    assert len(text) <= MAX_CHARS
    assert len(grid_rows(text)) <= MAX_GRID
    assert all(len(r) <= MAX_GRID + 8 for r in grid_rows(text))
    assert "more not shown" in text  # the long lists were cut, and say so
    assert "older not shown" in text
    assert "Failing rules" in text and "Playtest" in text  # what matters most stays


def test_the_cap_holds_even_when_tiny(paper, report, playtest, monkeypatch) -> None:
    monkeypatch.setattr(describe, "MAX_CHARS", 3500)
    text = describe_map(paper, report, playtest, [proposal(report, playtest)] * 5)
    assert len(text) <= 3500


def test_newest_proposals_are_kept(paper, report, playtest, monkeypatch) -> None:
    monkeypatch.setattr(describe, "MAX_CHARS", 6000)
    props = [
        {"round": 1, "actions": [{"action": "move_spawn", "spawn": "a", "to": [i, i]}]}
        for i in range(1, 60)
    ]
    text = describe_map(paper, report, playtest, props)
    assert "to=(59, 59)" in text and "to=(1, 1)" not in text
    assert "older not shown" in text


def test_grid_step_grows_with_the_map() -> None:
    steps = [describe._step_cells(synthetic(w, w, 0, 0)) * 0.5 for w in (80, 130, 250)]
    assert steps == [2.0, 2.5, 5.0]


@pytest.mark.parametrize("cap", [60, 500, 3000, 6000, 9000, 11000, 12000])
def test_the_cap_is_never_passed(paper, report, playtest, monkeypatch, cap) -> None:
    monkeypatch.setattr(describe, "MAX_CHARS", cap)
    many = [
        {
            "id": i,
            "kind": "must",
            "passed": i % 2 == 0,
            "value": 1.5,
            "threshold": 1.0,
            "location": [[1.5, 2.5]] * 9,
        }
        for i in range(1, 1000)
    ]
    props = [proposal({"rules": many}, playtest) for _ in range(50)]
    for layout in (paper, synthetic(240, 160, walls=MAX_WALLS, covers=MAX_COVERS)):
        assert len(describe_map(layout, many, playtest, props)) <= cap
        assert len(describe_map(layout, report, playtest, props)) <= cap


def test_a_flood_of_rules_cannot_push_out_the_playtest(paper, playtest) -> None:
    flood = [
        {
            "id": i,
            "kind": "must",
            "passed": i % 2 == 0,
            "value": 1.0,
            "threshold": 2.0,
            "location": [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
        }
        for i in range(1, 1000)
    ]
    props = [proposal({"rules": flood}, playtest) for _ in range(30)]
    text = describe_map(paper, flood, playtest, props)
    assert len(text) <= MAX_CHARS and "(cut)" not in text
    for part in (
        "Grid",
        "Failing rules:",
        "Passing rules:",
        "Playtest",
        "Kill zones:",
        "proposal 30",
    ):
        assert part in text
    assert text.count("  rule ") == describe.MAX_FAILING
    assert "more" in text.split("Passing rules:")[1].splitlines()[0]


def test_repeated_rule_ids_count_once_and_the_first_wins(paper) -> None:
    rules = [
        {"id": 3, "kind": "must", "passed": False, "value": 1.0, "threshold": 5.0, "unit": "s"},
        {"id": 3, "kind": "suggest", "passed": True, "value": 9.0, "threshold": 5.0},
        {"id": 4, "kind": "suggest", "passed": True, "value": 1.0, "threshold": 1.0},
        {"id": 4, "kind": "suggest", "passed": True, "value": 1.0, "threshold": 1.0},
    ]
    text = describe_map(paper, rules)
    assert text.count("rule 3 ") == 1 and "rule 3 No spawn camping (must): 1 s" in text
    assert "Passing rules: 4\n" in text + "\n"


ODD = [None, True, 7, 1.5, "x", [], {}, ["move_spawn"], {"a": 1}, [[]], [{}], float("nan")]


@pytest.mark.parametrize("odd", ODD, ids=repr)
def test_wrongly_typed_values_never_crash(paper, report, playtest, odd) -> None:
    rules = [
        {
            "id": 3,
            "kind": odd,
            "passed": False,
            "value": odd,
            "threshold": odd,
            "unit": odd,
            "location": odd,
            "name": odd,
        }
    ]
    rules.append({"id": odd, "kind": "must", "passed": False})
    play = {"rounds": odd, "normal": odd, "swapped": odd, "kill_zones": odd, "fair": odd}
    full = copy.deepcopy(playtest)
    full.update(rounds=odd, fair=odd, near_x_m=odd, spawn_a_win_ci95=odd, kill_zones=odd)
    full["normal"].update(kills=odd, a_win_rate=odd)
    full["swapped"].update(kills=odd, a_win_rate=odd)
    action = {"action": odd, "spawn": odd, "to": odd, "points": odd, "index": odd, "height": odd}
    props = [
        {"round": odd, "actions": odd, "check": odd, "playtest": odd},
        {
            "round": odd,
            "actions": [action, odd, [odd]],
            "check": {"rules": rules},
            "playtest": full,
        },
        odd,
    ]
    for given in (rules, {"rules": odd}, odd):
        describe_map(paper, given, full, props)
        describe_map(paper, given, play, props)
        describe_map(paper, report, odd, odd if isinstance(odd, list) else props)


def test_odd_values_read_as_unknown(paper) -> None:
    text = describe_map(
        paper,
        [{"id": 3, "kind": {}, "passed": False, "value": 2, "threshold": 5, "unit": "s"}],
        None,
        [{"actions": [{"action": ["move_spawn"], "to": [1, 2]}]}],
    )
    assert "rule 3 No spawn camping (?): 2 s, threshold 5 s" in text
    assert "unknown action to=(1, 2)" in text


def test_numbers_too_big_to_be_numbers_show_as_unknown(paper, playtest) -> None:
    huge = json.loads("1" + "0" * 400)  # json.loads accepts it as an int
    assert huge > 10**399
    rules = [{"id": 3, "kind": "must", "passed": False, "value": huge, "threshold": huge}]
    play = copy.deepcopy(playtest)
    play["normal"]["kills"] = huge
    play["rounds"] = huge
    play["spawn_a_win_rate"] = huge
    props = [{"actions": [{"action": "move_spawn", "spawn": "a", "to": [huge, 2]}]}]
    text = describe_map(paper, rules, play, props)
    assert "rule 3 No spawn camping (must): could not be measured" in text
    assert "move_spawn" in text and "to=" not in text.split("move_spawn")[1].splitlines()[0]
    assert "Kill zones" not in text
    assert "Spawn A's side wins ?" in text


TYPED_ROUNDS = {
    1: [{"action": "move_spawn", "spawn": "b", "to": [52.7, 18.7]}],
    2: [{"action": "move_objective", "to": [30.0, 20.0]}],
    3: [
        {"action": "add_cover", "centre": [10.0, 10.0], "size": [2.0, 2.0], "height": "low"},
        {"action": "move_cover", "index": 0, "by": [1.0, -1.0]},
        {"action": "resize_cover", "index": 1, "factor": 1.5},
    ],
    4: [
        {"action": "add_wall", "a": [5.0, 5.0], "b": [9.0, 5.0]},
        {"action": "shorten_wall", "index": 0, "end": "a", "by_m": 1.0},
        {"action": "open_gap", "index": 0, "at_m": 2.0, "width_m": 1.5},
    ],
}


@pytest.mark.parametrize("round_no", TYPED_ROUNDS)
def test_typed_actions_are_found_in_the_text(paper, report, playtest, round_no) -> None:
    typed = parse_actions(round_no, TYPED_ROUNDS[round_no])
    dumped = [a.model_dump(exclude_none=True) for a in typed]
    props = [{"round": round_no, "actions": dumped, "check": report, "playtest": playtest}]
    text = describe_map(paper, report, playtest, props)
    for item in dumped:
        assert f"    {item['action']}" in text
    assert "unknown action" not in text


def test_every_action_kind_reads_by_its_action_key(paper, report, playtest) -> None:
    extra = [
        (3, {"action": "set_cover_height", "index": 0, "height": "full"}),
        (4, {"action": "remove_cover", "index": 0}),
        (4, {"action": "remove_wall", "index": 0}),
    ]
    for round_no, raw in extra:
        dumped = [a.model_dump(exclude_none=True) for a in parse_actions(round_no, [raw])]
        props = [{"round": round_no, "actions": dumped, "check": report, "playtest": playtest}]
        assert f"    {raw['action']}" in describe_map(paper, report, playtest, props)


def test_walls_are_centre_lines_and_covers_say_their_side() -> None:
    no_cover = Layout.model_validate_json((FIXTURES / "planted-no-cover-a.layout.json").read_text())
    text = describe_map(no_cover)
    assert "Walls (centre lines, 0.4 m thick):" in text
    assert "  cover 5: low, x 45.2-46.8, y 10.2-11.8; 12.7 m from spawn B" in text
    assert "Cover by side: nearer spawn A none; nearer spawn B 8 low." in text
    assert "Spawn camping" not in text  # rule 3 passes there


def test_camping_spots_give_a_screen_that_fixes_rule_3(paper) -> None:
    markers = paper.markers.model_copy(update={"spawn_b": (57.0, 24.0)})  # round 1 of the run
    moved = paper.model_copy(update={"markers": markers})
    text = describe_map(moved)
    assert "  spawn A: 1294 spots (323.5 m²) in x 36.2-61.8, y 12.8-47.2 see it;" in text
    # It runs on to wall 16: ending at (23.1, 29.1) it left a 1 m passage beside it.
    view = (
        "    they lie in a 66.4° view from spawn A; a screen from (23.1, 22.6) to (23.1, 30.5) "
        "(7.9 m, 5 m from it; longer than a cover's 6 m) covers that view"
    )
    assert view in text and "spawn B:" not in text
    wall = [{"action": "add_wall", "a": [23.1, 22.6], "b": [23.1, 30.5]}]
    covers = [
        {"action": "add_cover", "centre": [23.1, 24.6], "size": [1, 4], "height": "full"},
        {"action": "add_cover", "centre": [23.1, 28.5], "size": [1, 4], "height": "full"},
    ]
    for round_no, raw in ((4, wall), (3, covers)):
        after = validate(moved, round_no, parse_actions(round_no, raw))
        assert next(r for r in check(after) if r.id == 3).passed


def test_the_screen_that_stops_short_of_wall_16_is_refused(paper) -> None:
    markers = paper.markers.model_copy(update={"spawn_b": (57.0, 24.0)})
    moved = paper.model_copy(update={"markers": markers})
    wall = {"action": "add_wall", "a": [23.1, 22.6], "b": [23.1, 29.1]}
    cover = {"action": "add_cover", "centre": [23.1, 25.85], "size": [1, 6], "height": "full"}
    for round_no, action in ((4, wall), (3, cover)):
        actions = parse_actions(round_no, [action])
        after = apply_actions(moved, round_no, actions)
        assert next(r for r in check(after) if r.id == 3).passed
        # Both leave a 1 m passage beside the screen while rule 9 already fails.
        with pytest.raises(ActionRefused, match=r"rule 9 .* gets worse after: 1 → 2 narrow gaps"):
            validate(moved, round_no, actions)


def test_a_view_too_wide_for_one_wall_asks_for_a_spawn_move(paper) -> None:
    text = describe_map(paper)  # as drawn, the spawns see each other
    assert "they span 103.3° around spawn A: move a spawn, or use several walls" in text
    # B's 11 m screen leaves slits at both ends; run on to walls 0 and 12 it is 14.9 m.
    assert "they span 95.7° around spawn B: move a spawn, or use several walls" in text
    assert "a screen from" not in text
    screens = describe._Screens(RuleContext(paper))
    line = [(43.1, 25.2), (40.6, 14.5)]
    ran = describe._run_ons(line, screens.index, screens.ctx.section("passage_width"))
    assert ran[0] == [(41.7, 26.0), (43.1, 25.2), (40.1, 12.3)]  # a piece to wall 12, on to wall 0
    assert all(describe._length(r) > 12 for r in ran)
    assert not screens.passes(line) and screens.settle(line) == ran[0]


def test_screens_that_add_no_passage_are_shown_as_they_are(paper) -> None:
    markers = paper.markers.model_copy(update={"spawn_a": (13.0, 34.0)})  # adds no passage
    text = describe_map(paper.model_copy(update={"markers": markers}))
    assert (
        "    they lie in a 8.7° view from spawn A; a screen from (15.3, 29.6) to (16, 30) "
        "(0.8 m, 5 m from it) covers that view\n"
    ) in text
    assert (
        "    they lie in a 51° view from spawn B; a screen from (42.2, 22) to (41.3, 17.3) "
        "(4.8 m, 5 m from it) covers that view\n"
    ) in text


BOX = [[[0, 0], [40, 0]], [[40, 0], [40, 40]], [[40, 40], [0, 40]], [[0, 40], [0, 0]]]


def boxed(walls: list, a: list, b: list, x: list, covers: tuple = (), box: bool = True) -> Layout:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [40, 40],
            "walls": [{"a": p, "b": q} for p, q in (BOX if box else []) + walls],
            "covers": [{"points": c, "height": "full"} for c in covers],
            "markers": {"spawn_a": a, "spawn_b": b, "objective": x},
        }
    )


ACROSS = [[[20, 0], [20, 20]], [[6, 29], [34, 29]]]  # a wall from the top, one across with doors


@pytest.mark.parametrize(
    ("end_y", "shown"),
    [
        (26.6, [(20.0, 20.0), (20.0, 26.6)]),  # a 2.0 m slit is wide enough: kept
        (26.7, [(20.0, 20.0), (20.0, 29.0)]),  # 1.9 m: runs on to the wall across
    ],
)
def test_a_screen_runs_on_only_past_a_slit_under_the_minimum(end_y, shown) -> None:
    layout = boxed(ACROSS, [5, 10], [35, 10], [20, 36])
    assert describe._Screens(RuleContext(layout)).settle([(20.0, 20.0), (20.0, end_y)]) == shown


@pytest.mark.parametrize(
    ("walls", "x", "line"),
    [
        (ACROSS, [20, 31.5], [(20.0, 20.0), (20.0, 27.0)]),  # the run-on comes 2.3 m from X
        (  # the run-on shuts spawn A in
            [[[20, 0], [20, 22]], [[0, 29], [36, 29]]],
            [30, 35],
            [(20.0, 22.0), (20.0, 27.4)],
        ),
    ],
)
def test_a_screen_whose_run_on_is_refused_is_not_offered(walls, x, line) -> None:
    screens = describe._Screens(RuleContext(boxed(walls, [5, 10], [35, 10], x)))
    ran = describe._run_ons(line, screens.index, screens.ctx.section("passage_width"))
    assert ran == [[line[0], (20.0, 29.0)]]
    assert screens.settle(line) is None


def square(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def test_a_screen_runs_straight_on_to_a_slanted_wall_ahead() -> None:
    layout = boxed([[[10, 25], [30, 33]]], [5, 10], [35, 10], [20, 36])
    screens = describe._Screens(RuleContext(layout))
    line = [(20.0, 20.0), (20.0, 26.5)]  # 1.6 m to the slanted wall's face, which lies ahead
    assert screens.settle(line) == [(20.0, 20.0), (20.0, 29.0)]


def test_a_second_piece_shorter_than_a_wall_may_be_is_not_offered() -> None:
    layout = boxed([[[20.9, 27], [34, 27]]], [5, 10], [35, 10], [20, 36])
    screens = describe._Screens(RuleContext(layout))
    line = [(20.0, 20.0), (20.0, 27.0)]  # the wall's end is 0.9 m to the side
    assert describe._run_ons(line, screens.index, screens.ctx.section("passage_width")) == []
    assert screens.settle(line) is None


def test_a_screen_runs_straight_on_to_a_cover_ahead() -> None:
    layout = boxed(ACROSS, [5, 10], [35, 10], [20, 36], (square(18, 27.5, 22, 28.8),))
    line = [(20.0, 20.0), (20.0, 26.0)]  # 1.3 m to the cover's edge
    assert describe._Screens(RuleContext(layout)).settle(line) == [(20.0, 20.0), (20.0, 27.5)]


def test_a_bent_screen_to_a_cover_beside_it_passes_validation_as_two_walls() -> None:
    layout = boxed(ACROSS, [5, 10], [35, 10], [20, 36], (square(21, 27.5, 24, 28.8),))
    line = [(20.0, 20.0), (20.0, 26.4)]  # the cover's corner is 1.3 m off to the side
    bent = describe._Screens(RuleContext(layout)).settle(line)
    assert bent == [(20.0, 20.0), (20.0, 26.4), (21.0, 27.5)]
    walls = [{"action": "add_wall", "a": a, "b": b} for a, b in zip(bent, bent[1:], strict=False)]
    validate(layout, 4, parse_actions(4, walls))


def test_an_end_inside_a_cover_leaves_no_slit_to_it() -> None:
    layout = boxed([], [5, 10], [35, 10], [20, 36], (square(18, 26, 22, 30),))
    index = describe._Screens(RuleContext(layout)).index
    assert describe._slit(index, (20.0, 28.0), 2.0, 0.5) is None  # 1.8 m from its edges, inside


def test_a_screen_runs_on_to_an_open_edge() -> None:
    open_below = [[[0, 0], [40, 0]], [[40, 0], [40, 30]], [[0, 30], [0, 0]], [[20, 0], [20, 20]]]
    layout = boxed(open_below, [5, 10], [35, 10], [10, 25], box=False)
    line = [(20.0, 20.0), (20.0, 28.0)]  # 1.6 m to the open edge's line at y 30
    assert describe._Screens(RuleContext(layout)).settle(line) == [(20.0, 20.0), (20.0, 30.0)]


def test_the_callers_rules_results_are_used_and_give_the_same_text(paper) -> None:
    markers = paper.markers.model_copy(update={"spawn_b": (57.0, 24.0)})
    moved = paper.model_copy(update={"markers": markers})
    results = check(moved)
    rules = [r.to_dict() for r in results]
    assert describe._results({"rules": rules}) == results == describe._results(rules)
    assert describe._results(rules[1:]) is None and describe._results([{"id": "x"}]) is None

    def screens(text: str) -> list[str]:
        return [line for line in text.splitlines() if line.startswith("    they")]

    reused, computed = describe_map(moved, {"rules": rules}), describe_map(moved, rules[1:])
    assert screens(reused) == screens(computed) and "(23.1, 30.5)" in reused


def test_a_screen_past_the_wall_cap_is_refused() -> None:
    full = synthetic(240, 160, walls=MAX_WALLS, covers=MAX_COVERS)
    spawns = {"spawn_a": (60.0, 60.0), "spawn_b": (90.0, 60.0)}
    full = full.model_copy(update={"markers": full.markers.model_copy(update=spawns)})
    assert describe_map(full).count(f"{describe.REFUSED}: move a spawn") == 2  # 151 walls each
    one_less = full.model_copy(update={"walls": full.walls[:-1]})
    bent = [(64.1, 56.3), (65.8, 61.6), (66.0, 63.0)]  # two pieces: 151 walls
    assert not describe._Screens(RuleContext(one_less)).passes(bent)


def test_a_refused_or_bent_screen_says_so() -> None:
    spots = np.array(far_group(-10) + far_group(10))
    refused = describe._view((0.0, 0.0), spots, "A", 0.5, lambda line: None)
    assert refused.endswith(f"; {describe.REFUSED}: move a spawn")
    bent = describe._view((0.0, 0.0), spots, "A", 0.5, lambda line: [(5.0, -3.0), *line])
    assert ", then to (" in bent and " m in 2 straight pieces, 5 m from it" in bent


def test_camping_spots_all_round_a_spawn_ask_for_a_spawn_move() -> None:
    markers = {"spawn_a": [10, 15], "spawn_b": [20, 15], "objective": [15, 25]}
    open_box = Layout.model_validate({**synthetic(30, 30, 0, 0).model_dump(), "markers": markers})
    text = describe_map(open_box)
    assert "around spawn A: move a spawn, or use several walls" in text
    assert "a screen from" not in text


def far_group(angle_deg: float, metres: float = 20.0) -> list[list[float]]:
    x, y = metres * np.cos(np.radians(angle_deg)), metres * np.sin(np.radians(angle_deg))
    return [[x + dx, y + dy] for dx in (0, 0.5) for dy in (0, 0.5)]


def test_a_spot_at_the_edge_of_the_view_inside_the_screen_asks_for_a_spawn_move() -> None:
    edge = [6.2 * np.cos(np.radians(45)), 6.2 * np.sin(np.radians(45))]  # 6.2 m out, 4.4 m ahead
    text = describe._view((0.0, 0.0), np.array([edge, *far_group(-45)]), "A", 0.5)
    assert text == "    some are nearer spawn A than a screen 5 m out: move a spawn"


def test_a_spot_at_the_edge_of_the_view_beyond_the_screen_keeps_the_screen() -> None:
    edge = [8 * np.cos(np.radians(45)), 8 * np.sin(np.radians(45))]  # 5.7 m ahead
    text = describe._view((0.0, 0.0), np.array([edge, *far_group(-45)]), "A", 0.5)
    assert text.startswith("    they lie in a ") and "a screen from (5, " in text


def test_a_lone_short_screen_is_offered_grown_to_two_metres_and_passes_validation() -> None:
    layout = boxed([], [5, 10], [35, 10], [20, 36])
    screens = describe._Screens(RuleContext(layout))
    got = screens.settle([(20.0, 20.0), (20.5, 20.4)])  # 0.64 m, touching nothing
    assert got is not None and np.hypot(got[1][0] - got[0][0], got[1][1] - got[0][1]) >= 2.0
    assert all(round(c, 1) == c for p in got for c in p)  # printed in tenths, still 2 m apart
    wall = [{"action": "add_wall", "a": got[0], "b": got[1]}]
    validate(layout, 4, parse_actions(4, wall))
    spots = np.array([[25.0, 10.0], [25.0, 10.5]])
    text = describe._view((5.0, 10.0), spots, "A", 0.5, screens.settle)
    shown = float(text.split("(")[-1].split(" m")[0])
    assert shown >= 2.0 and "covers that view" in text


def test_a_screen_joined_to_a_wall_or_bent_is_offered_as_it_is() -> None:
    layout = boxed([], [5, 10], [35, 10], [20, 36])
    screens = describe._Screens(RuleContext(layout))
    on_the_wall = [(20.0, 39.4), (20.0, 40.0)]  # one end on the box's wall
    assert screens._grown(on_the_wall) == on_the_wall
    bent = [(20.0, 20.0), (20.5, 20.4), (21.0, 20.0)]
    assert screens._grown(bent) == bent
