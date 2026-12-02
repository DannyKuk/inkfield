"""Large maps: the playtest builds each arena once, and the bots' sight answers as `Sight` does."""

import asyncio
import io
import json
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from app.agent import playtest_stage, playtest_worker
from app.bots import Arena, play_round, playtest, run, runs
from app.bots import arena as arena_module
from app.bots.arena import OpenCounts, PairSight, _changed
from app.layout import MAX_ALL_COVER_POINTS, MAX_COVERS, MAX_SIDE_M, MAX_WALLS, Layout
from app.rules.grid import Grid
from app.rules.sight import Sight

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{name}-sketch.layout.json").read_text())


def crowded() -> Layout:
    """60 x 40 m of crossing walls, full and low covers, a zero-length wall and flat cover edges."""
    rnd = random.Random(4)
    walls = [{"a": [30.0, 5.0], "b": [30.0, 5.0]}]
    for _ in range(40):
        x, y = rnd.uniform(2, 58), rnd.uniform(2, 38)
        walls.append(
            {"a": [x, y], "b": [min(59, max(1, x + rnd.uniform(-9, 9))), y + rnd.uniform(0, 1)]}
        )
    covers = []
    for k in range(30):
        x, y, s = rnd.uniform(3, 57), rnd.uniform(3, 37), rnd.uniform(0.5, 2)
        points = [[x, y], [x + s, y], [x + s, y + s]] + ([[x, y + s]] if k % 2 else [])
        covers.append({"points": points, "height": "full" if k % 3 else "low"})
    markers = {"spawn_a": [4.2, 4.3], "spawn_b": [55.7, 35.6], "objective": [30.1, 20.2]}
    data = {"version": 1, "size_m": [60.0, 40.0], "walls": walls, "covers": covers}
    return Layout.model_validate({**data, "markers": markers})


MAPS = {"paper": lambda: load("paper"), "digital": lambda: load("digital"), "crowded": crowded}


def probe_points(layout: Layout, arena: Arena, count: int) -> list[tuple[float, float]]:
    """Free cell centres, points off them, and points on and just off every blocker's ends."""
    rnd = random.Random(8)
    free = np.flatnonzero(~arena.blocked.ravel())
    points = [arena.xy(int(free[rnd.randrange(len(free))])) for _ in range(count)]
    points += [(x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3)) for x, y in points[:50]]
    ends = [p for w in layout.walls for p in (w.a, w.b)]
    ends += [p for c in layout.covers for p in c.points]
    for x, y in ends:
        points += [(x, y), (x + 0.2, y), (x, y - 0.2), (x + 0.2000001, y), (x - 0.25, y + 0.25)]
    return points


@pytest.mark.parametrize("name", MAPS)
def test_pair_sight_answers_as_sight(name):
    layout = MAPS[name]()
    arena = Arena(layout)
    pair, sight = PairSight(layout, arena.grid), Sight.from_layout(layout, arena.grid)
    points = probe_points(layout, arena, 300)
    rnd = random.Random(9)
    pairs = [(p, points[rnd.randrange(len(points))]) for p in points]
    pairs += list(zip(points, points[1:], strict=False))
    assert [pair.visible(a, b) for a, b in pairs] == [sight.visible(a, b) for a, b in pairs]
    targets = np.array(points[:400])
    for origin in points[::40]:
        assert np.array_equal(pair.visible_cells(origin), sight.visible_cells(origin))
        assert np.array_equal(
            pair.visible_from(origin, targets), sight.visible_from(origin, targets)
        )


@pytest.mark.parametrize("name", MAPS)
def test_many_targets_skip_the_box_table_and_answer_the_same(name, monkeypatch):
    layout = MAPS[name]()
    arena = Arena(layout)
    pair, sight = PairSight(layout, arena.grid), Sight.from_layout(layout, arena.grid)
    points = probe_points(layout, arena, 100)
    targets = np.array(points)
    monkeypatch.setattr(arena_module, "_BOX_TABLE_MAX", 0)
    for origin in points[::25]:
        assert np.array_equal(
            pair.visible_from(origin, targets), sight.visible_from(origin, targets)
        )


@pytest.mark.parametrize("name", MAPS)
@pytest.mark.parametrize("reach", [arena_module.COVER_REACH_M, arena_module.SHIELD_M])
def test_the_cover_mask_near_each_cover_is_the_one_over_the_whole_grid(name, reach):
    layout = MAPS[name]()
    grid = Arena(layout).grid
    xs, ys = grid.centres[..., 0], grid.centres[..., 1]
    whole = np.zeros(grid.shape, bool)
    for cover in layout.covers:
        if cover.height == "low":
            whole |= arena_module.point_in_polygon(xs, ys, cover.points)
            for i, a in enumerate(cover.points):
                dist = arena_module._segment_distance(xs, ys, a, cover.points[i - 1])
                whole |= dist <= reach
    assert whole.any() == any(c.height == "low" for c in layout.covers)
    assert np.array_equal(arena_module._cover_mask(layout, grid, reach), whole)


class SightOnly(PairSight):
    """The rules' `Sight` behind the bots' sight calls: the arena as it was built before."""

    def __init__(self, layout: Layout, grid):
        super().__init__(layout, grid)
        self.rules = Sight.from_layout(layout, grid)

    def visible(self, a, b):
        return self.rules.visible(a, b)

    def visible_cells(self, origin):
        return self.rules.visible_cells(origin)

    def visible_from(self, origin, targets):
        return self.rules.visible_from(origin, targets)


@pytest.mark.parametrize("name", MAPS)
def test_an_arena_on_pair_sight_plays_as_one_on_sight(name, monkeypatch):
    layout = MAPS[name]()
    fast = Arena(layout)
    monkeypatch.setattr(arena_module, "PairSight", SightOnly)
    slow = Arena(layout)
    assert np.array_equal(fast.open, slow.open)
    assert fast.lanes == slow.lanes
    for a, b in ((fast, slow), (fast.swapped(), slow.swapped())):
        assert all(play_round(a, s) == play_round(b, s) for s in range(40))


def test_runs_gives_each_seeds_run():
    paper = load("paper")
    expected = [run(paper, rounds=60, seed=s, workers=1) for s in (3, 4, 5)]
    assert list(runs(paper, 60, [3, 4, 5], workers=1)) == expected
    assert list(runs(paper, 60, [3, 4, 5], workers=2)) == expected
    assert list(runs(paper, 20, [3, 4], workers=2)) == [run(paper, 20, s) for s in (3, 4)]


class CountedPool(ProcessPoolExecutor):
    made = 0

    def __init__(self, *args, **kwargs):
        CountedPool.made += 1
        super().__init__(*args, **kwargs)


def test_the_playtest_builds_one_arena_and_one_pool_for_all_its_batches(monkeypatch):
    """A map at the size caps takes about 30 s to build an arena: once a batch was 4 times that."""
    paper = load("paper")
    built = []
    monkeypatch.setattr(playtest, "Arena", lambda *a, **kw: built.append(1) or Arena(*a, **kw))
    assert len(list(runs(paper, 20, [1, 2, 3, 4], workers=1))) == 4
    assert len(built) == len(playtest.PLACEMENTS)

    monkeypatch.setattr(playtest, "ProcessPoolExecutor", CountedPool)
    CountedPool.made = 0
    assert len(list(runs(paper, 60, [1, 2, 3, 4], workers=2))) == 4
    assert CountedPool.made == 1


def test_the_playtest_child_plays_its_batches_through_one_runs_call(monkeypatch, capsys):
    calls = []

    def counted_runs(layout, rounds, seeds):
        calls.append(list(seeds))
        return runs(layout, rounds, seeds, workers=1)

    paper = load("paper")
    monkeypatch.setattr(playtest_worker, "runs", counted_runs)
    job = {"layout": paper.model_dump(mode="json"), "rounds": 5, "seeds": [7, 8]}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(job)))
    playtest_worker.main()
    lines = capsys.readouterr().out.splitlines()
    assert calls == [[7, 8]] and len(lines) == 2


def changes(layout: Layout) -> dict[str, Layout]:
    """Fix-round-like changes: blockers gone, new, moved, made low or full, and none at all."""
    data = layout.model_dump(mode="json")
    w, h = layout.size_m
    wall = {"a": [w / 2, h / 3], "b": [w / 2 + 6, h / 3]}
    full = next((i for i, c in enumerate(data["covers"]) if c["height"] == "full"), 0)

    def edit(fn) -> Layout:
        copy = json.loads(json.dumps(data))
        fn(copy)
        return Layout.model_validate(copy)

    def move(d):
        d["covers"][full]["points"] = [[x + 1.5, y - 1.0] for x, y in d["covers"][full]["points"]]

    def flip(d):
        d["covers"][0]["height"] = "low" if d["covers"][0]["height"] == "full" else "full"

    return {
        "same": layout,
        "wall gone": edit(lambda d: d["walls"].pop(0)),
        "wall added": edit(lambda d: d["walls"].append(wall)),
        "wall twice": edit(lambda d: d["walls"].append(d["walls"][0])),
        "cover moved": edit(move),
        "cover made low or full": edit(flip),
        "cover gone": edit(lambda d: d["covers"].pop(full)),
    }


@pytest.mark.parametrize("name", MAPS)
def test_the_openness_map_from_counts_is_the_one_built_whole(name):
    base = MAPS[name]()
    counts = OpenCounts(base)
    for what, layout in changes(base).items():
        whole, counted = Arena(layout), Arena(layout, counts=counts)
        assert counts.diff(counted.sight) is not None
        assert np.array_equal(whole.open, counted.open), what
        assert whole.lanes == counted.lanes, what


@pytest.mark.parametrize("name", MAPS)
def test_pairs_seen_at_once_are_seen_as_one_by_one(name):
    layout = MAPS[name]()
    arena = Arena(layout)
    points = probe_points(layout, arena, 40)
    origins, targets = np.array(points[:120]), np.array(points[::3])
    pairs = np.random.default_rng(5).random((len(origins), len(targets))) < 0.7
    seen = arena.sight.visible_pairs(origins, targets, pairs)
    for i, origin in enumerate(points[:120]):
        one = arena.sight.visible_from(origin, targets)
        assert np.array_equal(seen[i], one & pairs[i]), i


def test_changed_blockers_count_repeats():
    assert _changed(["a", "b", "b", "c"], ["b", "c", "c", "d"]) == ([0, 1], [1, 3])
    assert _changed([], ["a"]) == ([], [0]) and _changed(["a"], ["a"]) == ([], [])


def slowest_at_the_caps() -> Layout:
    """The slowest playtest found within the caps: an outline, then every wall and cover edge laid
    nearly corner to corner in one band, so each one's box covers most of the map."""
    side = MAX_SIDE_M
    corners = [(0.0, 0.0), (side, 0.0), (side, side), (0.0, side)]
    walls = [{"a": corners[i - 1], "b": corners[i]} for i in range(4)]
    for k in range(MAX_WALLS - 4):
        o = 0.02 * k
        walls.append({"a": [10 + o, 2.0], "b": [248.0, 240.0 - o]})
    covers = []
    for k in range(MAX_COVERS):
        o = 0.02 * k + 0.01
        points = [[10 + o, 2.0], [248.0, 240.0 - o], [248.0, 240.1 - o], [10.1 + o, 2.0]]
        covers.append({"points": points, "height": "full"})
    markers = {"spawn_a": [15.0, 235.0], "spawn_b": [140.0, 235.0], "objective": [40.0, 180.0]}
    data = {"version": 1, "size_m": [side, side], "walls": walls, "covers": covers}
    return Layout.model_validate({**data, "markers": markers})


@pytest.mark.parametrize("name", ["slowest", "crossing walls"])
def test_pair_sight_sees_the_cells_sight_sees_at_the_caps(name):
    from tests.test_check_bounds import at_the_caps

    layout = slowest_at_the_caps() if name == "slowest" else Layout.model_validate(at_the_caps())
    grid = Grid.from_layout(layout)
    pair, sight = PairSight(layout, grid), Sight.from_layout(layout, grid)
    rnd = random.Random(3)
    origins = [layout.markers.objective, (rnd.uniform(0, 250), rnd.uniform(0, 250))]
    for origin in origins[: 1 if name == "slowest" else 2]:  # the rules' Sight is slow there
        assert np.array_equal(pair.visible_cells(origin), sight.visible_cells(origin))


def test_the_slowest_map_fills_the_caps_and_stops_within_the_backstop():
    layout = slowest_at_the_caps()
    assert layout.size_m == (MAX_SIDE_M, MAX_SIDE_M)
    assert (len(layout.walls), len(layout.covers)) == (MAX_WALLS, MAX_COVERS)
    assert sum(len(c.points) for c in layout.covers) == MAX_ALL_COVER_POINTS
    assert playtest_stage.TIMEOUT_S >= 3 * playtest_stage.BUDGET_S


@pytest.mark.skipif(os.environ.get("CI") == "true", reason="timing depends on the machine")
@pytest.mark.budget
@pytest.mark.serial
@pytest.mark.real_stages
def test_the_slowest_map_within_the_caps_plays_within_the_budget():
    layout = slowest_at_the_caps().model_dump(mode="json")
    start = time.perf_counter()
    report = asyncio.run(playtest_stage.playtest_layout(layout, 0, lambda _: None))
    assert time.perf_counter() - start < playtest_stage.BUDGET_S  # about 44 s on a laptop
    assert report["rounds"] == playtest_stage.BATCHES * playtest_stage.ROUNDS_PER_BATCH
