"""The spread: X and both spawns nudged over 16 versions, and the likely range of the share."""

import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest

from app.agent import playtest_stage
from app.agent.playtest_stage import is_borderline, merge
from app.bots import Arena, run
from app.bots.arena import placed
from app.bots.playtest import (
    NUDGES,
    PLACEMENTS,
    SPREAD_M,
    VERSIONS,
    arenas,
    likely_range,
    nudged,
)
from app.fixes.outcome import goal_misses
from app.layout import Layout
from app.rules.grid import Grid
from tests.test_bots_objective import box
from tests.test_bots_sim import load

FIXTURES = Path(__file__).parent / "fixtures"
MARKERS = ("objective", "spawn_a", "spawn_b")  # the table's order


def v2() -> Layout:
    """The walkthrough's map after round 1 (round 2's map before)."""
    return Layout.model_validate_json((FIXTURES / "walkthrough-round2.layout.json").read_text())


def v3() -> Layout:
    """Round 2's card: X moved 0.6 m, which read 50.5% "fair" on the four placements alone."""
    m = v2().markers
    return v2().model_copy(update={"markers": m.model_copy(update={"objective": (39.9, 32.8)})})


def spots(layout: Layout) -> np.ndarray:
    return np.array([getattr(layout.markers, name) for name in MARKERS])


# the nudges


def test_the_nudge_table_is_fixed_and_averages_to_the_drawn_spot():
    assert NUDGES.shape == (VERSIONS, 3, 2) == (16, 3, 2)
    levels = np.linspace(-SPREAD_M, SPREAD_M, VERSIONS)
    for m in range(3):
        for d in range(2):
            assert np.allclose(np.sort(NUDGES[:, m, d]), levels)  # each value once
    assert np.allclose(NUDGES.mean(axis=0), 0)
    # pinned: a reshuffle would move every bot number
    third = 1 / 30
    assert np.allclose(NUDGES[0], [[0.5, 13 * third], [-0.5, 11 * third], [third, -3 * third]])
    assert np.allclose(NUDGES[1], [[13 * third, 0.5], [-third, -9 * third], [9 * third, -third]])


def test_the_versions_average_to_the_drawn_spots_where_nothing_stays():
    layout = v2()
    versions = nudged(layout)
    assert len(versions) == VERSIONS
    moved = np.array([spots(v) for v in versions])
    assert np.allclose(moved - spots(layout), NUDGES)
    assert np.allclose(moved.mean(axis=0), spots(layout))
    assert nudged(layout) == versions  # the same every time
    assert all(v.walls == layout.walls and v.covers == layout.covers for v in versions)


def test_a_nudge_off_the_sheet_stays_at_the_drawn_spot():
    layout = Layout.model_validate(
        {
            "version": 1,
            "size_m": [30.0, 20.0],
            "walls": [],
            "covers": [],
            "markers": {
                "spawn_a": [0.2, 10.25],
                "spawn_b": [27.25, 10.25],
                "objective": [15.25, 10.25],
            },
        }
    )
    versions = nudged(layout)
    a = np.array([v.markers.spawn_a for v in versions])
    off = NUDGES[:, 1, 0] < -0.2
    assert off.sum() == 5
    assert np.allclose(a[off], (0.2, 10.25))
    # in the drawn spot's own cell the cleared square is the same: the nudge holds
    same_cell = (~off) & (np.floor((10.25 + NUDGES[:, 1, 1]) / 0.5) == 20) & (NUDGES[:, 1, 0] < 0.3)
    assert same_cell.sum() == 4
    assert np.allclose(a[same_cell], np.array([0.2, 10.25]) + NUDGES[same_cell, 1])
    # X, far from the edge, moves in every version
    x = np.array([v.markers.objective for v in versions])
    assert np.allclose(x, np.array([15.25, 10.25]) + NUDGES[:, 0])


WALLED = {
    # X's 7 x 7 cleared cells end near a wall, and the spawns near the outline
    "wall at 17.3": (lambda: box((30.5, 20.5), walls=[((17.3, 5.0), (17.3, 15.5))]), 12),
    "wall at 13.3": (lambda: box((30.5, 20.5), walls=[((13.3, 5.0), (13.3, 15.5))]), 12),
    "paper": (lambda: load("paper"), 6),
}


@pytest.mark.parametrize("name", WALLED)
def test_no_version_opens_a_wall_or_cover_the_drawn_spots_dont(name):
    make, stays = WALLED[name]
    layout = make()
    drawn = {}
    for k, a in enumerate(arenas(layout)):
        off = PLACEMENTS[k % 4]
        if off not in drawn:  # the drawn markers' arena at the same placement
            there = placed(layout, off)
            drawn[off] = Grid.from_layout(there).blocked & ~Arena(there, offset=off).blocked
        opened = Grid.from_layout(a.layout).blocked & ~a.blocked
        assert not (opened & ~drawn[off]).any(), f"version {k}"
    kept = sum(
        getattr(v.markers, m) == getattr(layout.markers, m) for v in nudged(layout) for m in MARKERS
    )
    assert kept == stays  # of 48: the others move


def test_the_versions_play_at_the_placements_in_turn():
    played = arenas(load("paper"))
    assert len(played) == VERSIONS
    assert [a.offset for a in played] == [PLACEMENTS[k % 4] for k in range(VERSIONS)]


def test_a_placements_versions_share_its_probes_with_the_same_arenas():
    layout = load("paper")
    shared = arenas(layout)
    for k, version in enumerate(nudged(layout)):
        alone = Arena(placed(version, PLACEMENTS[k % 4]), offset=PLACEMENTS[k % 4])
        a = shared[k]
        assert np.array_equal(a.blocked, alone.blocked) and np.array_equal(a.open, alone.open)
        assert a.lanes == alone.lanes and a.static_path_m == alone.static_path_m


def test_a_map_too_large_for_the_placements_plays_as_drawn_with_no_range(monkeypatch):
    monkeypatch.setattr("app.bots.playtest.PLACED_MAX_BLOCKERS", 0)
    result = run(load("paper"), rounds=40, seed=3, workers=1)
    assert len(result.versions) == 1 and result.spawn_a_likely is None


# the likely range


def test_the_likely_range_compares_each_version_with_its_placement_only():
    # the placements differ a lot, the versions at each one by 0.02 either way
    shares = [0.40, 0.50, 0.60, 0.70] * 2 + [0.42, 0.52, 0.62, 0.72] * 2
    versions = [[round(s * 1000), 1000] for s in shares]
    lo, hi = likely_range(0.56, versions)
    var = 4 * 0.01**2 / 3  # each placement's 4 versions: 0.01 from their mean
    se = (4 * var / 4) ** 0.5 / 4
    assert (lo, hi) == pytest.approx((0.56 - 1.96 * se, 0.56 + 1.96 * se))


def test_no_likely_range_without_two_versions_at_every_placement():
    assert likely_range(0.5, [[500, 1000]] * 4) is None
    assert likely_range(0.5, [[500, 1000]] * 15) is None
    assert likely_range(0.5, [[500, 1000]] * 4 + [[0, 0]] * 12) is None
    assert likely_range(None, [[500, 1000]] * 16) is None
    assert likely_range(0.5, None) is None


def test_the_versions_count_every_decided_round_once():
    result = run(load("paper"), rounds=40, seed=3, workers=1)
    wins = result.normal.a_wins + result.swapped.b_wins
    decided = sum(s.a_wins + s.b_wins for s in (result.normal, result.swapped))
    assert len(result.versions) == VERSIONS
    assert np.sum(result.versions, axis=0).tolist() == [wins, decided]


def test_the_playtest_stage_adds_its_batches_versions():
    parts = [run(load("paper"), rounds=40, seed=s, workers=1) for s in (0, 1)]
    both = merge(parts)
    assert both.versions == np.add(parts[0].versions, parts[1].versions).tolist()
    assert both.spawn_a_likely == likely_range(both.spawn_a_win_rate, both.versions)
    old = [dataclasses.replace(p, versions=None, spawn_a_likely=None) for p in parts]
    assert merge(old).versions is None and merge(old).spawn_a_likely is None


def test_an_old_saved_result_with_no_versions_still_loads():
    data = run(load("paper"), rounds=4, seed=0, workers=1).to_dict()
    del data["versions"], data["spawn_a_likely"]
    loaded = playtest_stage._from_dict(json.loads(json.dumps(data)))
    assert loaded.versions is None and loaded.spawn_a_likely is None
    assert is_borderline(data) is False


# the case the rule was made for


@pytest.fixture(scope="module")
def retests():
    """v2 and v3 as a fix round re-tests them: seed 1250, 4000 rounds per side."""
    return {
        name: run(layout(), rounds=4000, seed=1250, workers=4)
        for name, layout in [("v2", v2), ("v3", v3)]
    }


def test_v3_reads_unfair_and_borderline_and_v2_further_out(retests):
    """With support on the flankers' route v3 is back on the edge: 56.1%, its likely range
    reaches below 55%, and a play on the edge says borderline; v2 stays clear of it."""
    a, b = retests["v2"], retests["v3"]
    assert is_borderline(b)
    lo, _ = b.spawn_a_likely
    assert lo < 0.55 < b.spawn_a_win_rate
    assert abs(a.spawn_a_win_rate - 0.5) > abs(b.spawn_a_win_rate - 0.5)
    assert goal_misses(0, a) == goal_misses(0, b) == 1
    assert not is_borderline(a)
