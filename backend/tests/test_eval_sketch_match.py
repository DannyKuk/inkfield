"""The eval match rule: the case table, the keys scored against themselves, the ignored openings."""

from math import dist, hypot
from pathlib import Path

import numpy as np
import pytest

from app.evals import sketch_match as sm
from app.evals.sketch_match import Plan, marker_hits, score
from app.layout import Layout

MAPS = Path(__file__).parent / "fixtures" / "eval_maps"
NAMES = sorted(p.name.removesuffix(".layout.json") for p in MAPS.glob("*.layout.json"))


def load(name: str) -> Plan:
    return Plan.from_layout(Layout.model_validate_json((MAPS / f"{name}.layout.json").read_text()))


def box(x: float, y: float, w: float, h: float) -> tuple[tuple[float, float], ...]:
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def plan(walls=(), covers=()) -> Plan:
    return Plan(tuple(walls), tuple(covers), ())


def counts(s: sm.Score) -> tuple[float, float, float]:
    return round(s.walls.tp, 2), round(s.walls.fn, 2), round(s.walls.fp, 2)


WALL = ((0.0, 0.0), (10.0, 0.0))
LONG = ((0.0, 0.0), (20.0, 0.0))


def test_wall_table_rows() -> None:
    key = plan([WALL])
    rows = {
        "side 0.5": ([((0, 0.5), (10, 0.5))], (1, 0, 0)),
        "bent a little": ([((0, 0), (5, 0.7)), ((5, 0.7), (10, 0))], (1, 0, 0)),
        "two pieces end to end": ([((0, 0), (5, 0)), ((5, 0), (10, 0))], (1, 0, 0)),
        "two pieces overlapping": ([((0, 0), (6, 0)), ((4, 0), (10, 0))], (1, 0, 0)),
        "two strokes": ([((0, 0), (10, 0)), ((0, 0.2), (10, -0.2))], (1, 0, 0)),
        "side 1.5": ([((0, 1.5), (10, 1.5))], (0, 1, 1)),
        "missing": ([], (0, 1, 0)),
        "letter stroke": ([WALL, ((30, 30), (30, 32))], (1, 0, 1)),
        "runs on 1.5": ([((0, 0), (11.5, 0))], (1, 0, 1)),
        "runs on 1.2": ([((0, 0), (11.2, 0))], (1, 0, 0)),
        "stub under 0.5": ([WALL, ((30, 30), (30, 30.4))], (1, 0, 0)),
    }
    for name, (reading, want) in rows.items():
        assert counts(score(key, plan(reading))) == want, name


def test_a_wall_bent_1_5_m_at_its_middle_is_partial_with_the_bulge_as_an_extra() -> None:
    s = score(plan([WALL]), plan([((0, 0), (5, 1.5)), ((5, 1.5), (10, 0))]))
    assert s.walls.tp == pytest.approx(0.56, abs=0.01)
    assert s.walls.fn == pytest.approx(0.44, abs=0.01)
    assert s.walls.fp == 1


DOOR = plan([((0, 0), (10, 0)), ((12.6, 0), (22.6, 0))])  # 2.2 m clear


def read_door(left: float, right: float, extra=()) -> Plan:
    return plan([((0, 0), (left, 0)), ((right, 0), (22.6, 0)), *extra])


def test_door_rows() -> None:
    assert sm.classify(sm.gaps_of(DOOR)[0].width) == "open"
    shut = score(DOOR, read_door(10, 12.6, [((10, 0), (12.6, 0))]))
    assert (shut.openings.tp, shut.openings.fn, shut.openings.fp) == (0, 1, 0)
    assert counts(shut) == (2, 1, 0)  # the closing stroke is not an extra
    narrow = score(DOOR, read_door(10.4, 12.2))  # 1.4 m clear
    assert counts(narrow) == (2, 1, 0)
    inward = score(DOOR, read_door(10.5, 12.1))
    assert counts(inward) == (2, 1, 0)
    same = score(DOOR, read_door(10.3, 12.3))  # 1.6 m clear: still narrow vs 2.2 m open -> miss
    assert counts(same) == (2, 1, 0)
    wider = score(DOOR, read_door(9.7, 12.9))  # 2.8 m clear: still open
    assert counts(wider) == (3, 0, 0)


def test_a_gap_drawn_into_a_closed_wall_is_one_extra_opening_not_a_missing_wall() -> None:
    key = plan([LONG])
    s = score(key, plan([((0, 0), (9, 0)), ((12.5, 0), (20, 0))]))  # 3.1 m clear
    assert (s.openings.tp, s.openings.fn, s.openings.fp) == (0, 0, 1)
    assert counts(s) == (1, 0, 1)
    pen = score(key, plan([((0, 0), (9, 0)), ((9.7, 0), (20, 0))]))  # 0.3 m clear: shut
    assert counts(pen) == (1, 0, 0)
    small = score(key, plan([((0, 0), (9, 0)), ((10.5, 0), (20, 0))]))  # 1.1 m clear, covered
    assert counts(small) == (1, 0, 1)


def test_a_short_wall_missing_between_two_others_is_one_extra_opening_and_not_a_miss() -> None:
    key = plan([((0, 0), (10, 0)), ((10, 0), (10, 3)), ((10, 3), (20, 3))])
    assert not sm.gaps_of(key)
    s = score(key, plan([((0, 0), (10, 0)), ((10, 3), (20, 3))]))
    assert (s.openings.fp, s.openings.fn) == (1, 0)
    assert counts(s) == (2, 0, 1)


def test_a_cover_row_each() -> None:
    crate = ("low",)
    key = plan(covers=[(box(10, 10, 2, 2), "low")])
    assert counts(score(key, plan(covers=[(box(10.5, 10, 2, 2), "low")]))) == (0, 0, 0)

    def cover(reading_cover, key_cover=None):
        key_cover = key_cover or (box(10, 10, 4, 4), "low")
        return score(plan(covers=[key_cover]), plan(covers=[reading_cover])).covers

    assert (cover((box(10.5, 10.5, 3, 3), "low")).tp, cover((box(10.5, 10.5, 3, 3), "low")).fp) == (
        1,
        0,
    )
    small = cover((box(11, 11, 2, 2), "low"))
    assert (round(small.tp, 2), round(small.fn, 2), small.fp) == (0.25, 0.75, 0)
    turned = score(
        plan(covers=[(box(10, 7, 1, 6), "low")]), plan(covers=[(box(7.5, 9.5, 6, 1), "low")])
    ).covers
    assert turned.tp == pytest.approx(0.37, abs=0.02) and turned.fp == 0
    tall = cover((box(9, 9, 6, 6), "low"), (box(6, 6, 12, 12), "full"))
    assert (tall.tp, tall.fn, tall.fp) == (0, 1, 0)
    other = cover((box(10, 10, 4, 4), "full"))
    assert (other.tp, other.fn, other.fp) == (0, 1, 0)
    off = cover((box(12, 10, 4, 4), "low"))
    assert (off.tp, off.fn, off.fp) == (0, 1, 1)
    extra = score(key, plan(covers=[(box(10, 10, 2, 2), "low"), (box(40, 40, 3, 3), "low")])).covers
    assert (extra.tp, extra.fp) == (1, 1)
    assert crate


@pytest.mark.parametrize(("dx", "dy", "credit"), [(1.0, 1.0, 0.38), (1.4, 0.0, 0.59)])
def test_a_cover_two_metres_square_1_4_m_off_is_partial_by_its_outline(
    dx: float, dy: float, credit: float
) -> None:
    key = plan(covers=[(box(10, 10, 2, 2), "low")])
    s = score(key, plan(covers=[(box(10 + dx, 10 + dy, 2, 2), "low")]))
    assert s.covers.tp == pytest.approx(credit, abs=0.01) and s.covers.fp == 0


def test_a_cover_left_open_and_read_as_walls_is_one_miss_and_no_extras() -> None:
    sq = box(10, 10, 4, 4)
    key = plan(covers=[(sq, "low")])
    walls = [(sq[i], sq[(i + 1) % 4]) for i in range(4)]
    s = score(key, plan(walls=walls))
    assert (s.covers.tp, s.covers.fn) == (0, 1)
    assert s.walls.fp == 0


def test_key_walls_read_as_a_cover_are_the_walls_miss_only() -> None:
    sq = box(10, 10, 4, 4)
    key = plan(walls=[(sq[i], sq[(i + 1) % 4]) for i in range(4)])
    s = score(key, plan(covers=[(sq, "low")]))
    assert (s.walls.tp, s.walls.fn) == (0, 4)
    assert s.covers.fp == 0


def test_markers() -> None:
    key = Plan(markers=(("A", (10, 10)), ("B", (30, 10)), ("X", (20, 30))))
    ok = marker_hits(key, [("A", (11, 10)), ("B", (30, 11)), ("X", (20, 29))], True)
    assert all(ok.values())
    far = marker_hits(key, [("A", (12, 10)), ("B", (30, 10)), ("X", (20, 30))], True)
    assert far == {"A": False, "B": True, "X": True}
    swapped = marker_hits(key, [("A", (30, 10)), ("B", (10, 10)), ("X", (20, 30))], True)
    assert swapped == {"A": False, "B": False, "X": True}
    blobs = [("", (10, 10)), ("", (31, 10)), ("", (20, 30))]
    assert all(marker_hits(key, blobs, False).values())
    wall = Plan(walls=(((10.5, 0.0), (10.5, 20.0)),), markers=key.markers)
    assert marker_hits(wall, [("A", (11, 10))], True)["A"] is False
    assert sm.letter_truth(key, (10.5, 10)) == "A" and sm.letter_truth(key, (50, 50)) == "other"


@pytest.mark.parametrize("name", NAMES)
def test_every_key_scored_against_itself_is_perfect(name: str) -> None:
    key = load(name)
    s = score(key, key)
    assert s.walls.fn == s.walls.fp == s.covers.fn == s.covers.fp == 0, s.notes
    assert s.walls.tp > 0 and s.covers.tp > 0
    assert all(marker_hits(key, key.markers, True).values())


def slip_towards(
    plan_: Plan, point: tuple[float, float], other: tuple[float, float]
) -> Plan | None:
    """The cover standing at `point` moves 0.5 m towards `other`, or the wall end there does;
    None when `point` is on the side of a wall, which a hand slip does not move as a whole."""
    d = dist(point, other)
    step = (0.5 * (other[0] - point[0]) / d, 0.5 * (other[1] - point[1]) / d)

    def shift(p):
        return (p[0] + step[0], p[1] + step[1])

    for i, (pts, h) in enumerate(plan_.covers):
        if sm._near(np.array([point]), sm._poly_segs(pts), 1e-6)[0]:
            covers = list(plan_.covers)
            covers[i] = (tuple(shift(p) for p in pts), h)
            return Plan(plan_.walls, tuple(covers), plan_.markers)
    for i, w in enumerate(plan_.walls):
        for k, p in enumerate(w):
            if dist(p, point) <= 0.25:
                walls = list(plan_.walls)
                walls[i] = (shift(w[0]), w[1]) if k == 0 else (w[0], shift(w[1]))
                return Plan(tuple(walls), plan_.covers, plan_.markers)
    return None


@pytest.mark.parametrize("name", ["03-rooms", "05-courtyard"])
def test_a_reading_gap_where_key_obstacles_stand_4_to_5_5_m_clear_is_neither(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = load(name)
    band = [g for g in sm.ignored_gaps(key) if 4.0 <= g.width < 4.6]
    assert band
    kept = sm.ignored_gaps
    tried = 0
    for g in band:  # both sides slip 0.5 m inward: the pair now stands under 4 m clear
        half = slip_towards(key, g.a, g.b)
        read = half and slip_towards(half, g.b, g.a)
        if read is None:
            continue
        tried += 1
        near = [
            r
            for r in sm.gaps_of(read)
            if hypot(r.middle[0] - g.middle[0], r.middle[1] - g.middle[1]) < 0.8
        ]
        assert near and near[0].width < sm.OPENING_M, g  # the slip makes an opening the key lacks
        s = score(key, read)
        assert (s.openings.fp, s.openings.fn, s.walls.fp, s.walls.fn) == (0, 0, 0, 0), (g, s.notes)
        monkeypatch.setattr(sm, "ignored_gaps", lambda _: [])  # without the rule it is an extra
        assert score(key, read).openings.fp >= 1, g
        monkeypatch.setattr(sm, "ignored_gaps", kept)
    assert tried >= 2
