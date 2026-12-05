"""Rule 9's lane limits read a drawing exactly on a limit by its written value, anywhere."""

import random

import pytest

from app.layout import Layout
from tests.rule9_cases import OUTLINE, SPAWNS, divider, rect, side_entrance, street
from tests.test_rule9_cases import reversed_drawing, shifted, turned
from tests.test_rule9_lanes_noise import drawn, on_sheet, read


def make(walls, covers=()) -> dict:
    return Layout.model_validate(
        {
            "version": 1,
            "size_m": [40.0, 30.0],
            "walls": [{"a": list(a), "b": list(b)} for a, b in OUTLINE + list(walls)],
            "covers": [{"points": [list(p) for p in pts], "height": h} for pts, h in covers],
            "markers": {"spawn_a": SPAWNS["a"], "spawn_b": SPAWNS["b"], "objective": SPAWNS["x"]},
        }
    ).model_dump(mode="json")


def resume(off: float) -> dict:
    """Row crate-long-behind-door: a 2 m crate 0.7 m behind a 1.0 m door, the door wall's upper
    piece drawn `off` m off its line (minus: away from the crate)."""
    walls = divider((10.7, 1.0))
    up = [w for w in walls if max(w[0][1], w[1][1]) <= 10.01]
    rest = [w for w in walls if w not in up]
    x = 20.0 + off
    return make(
        rest + [((x, a[1]), (x, b[1])) for a, b in up], [(rect(20.9, 10.2, 22.9, 12.2), "full")]
    )


def wide(opening: float) -> dict:
    """The row's crate and 1.0 m door wall, but the door wall's upper piece resumes after an
    opening `opening` m clear."""
    walls = divider((10.7, 1.0))
    rest = [w for w in walls if max(w[0][1], w[1][1]) > 10.01]
    up = ((20.0, 1.0), (20.0, round(11.4 - opening - 0.4, 3)))
    return make(rest + [up], [(rect(20.9, 10.2, 22.9, 12.2), "full")])


def fenced(ahead: float) -> dict:
    """A 1.6 m hall (outline to outline, y 5-7) with an entrance in its top wall, and a fence along
    that wall whose own face stands `ahead` m nearer the hall's floor than the wall's centre line
    (at y 5.0 the float sum falls just under the limit before the slack)."""
    top = [((1.0, 5.0), (14.0, 5.0)), ((18.4, 5.0), (39.0, 5.0)), ((1.0, 7.0), (39.0, 7.0))]
    d = make(top)
    pts = rect(21.0, 5.0, 31.0, round(5.2 + ahead, 3))
    d["covers"].append({"points": [list(p) for p in pts], "height": "low", "fence": True})
    return d


def strip(top: float) -> dict:
    """A 0.6 m strip between a wall (face y 13.2) and a full cover (top 13.8), 12 m long; a low
    cover at x 15.5-16.5 from y `top` down into the full cover."""
    full = (rect(10.0, 13.8, 22.0, 15.0), "full")
    return make([((10.0, 13.0), (22.0, 13.0))], [full, (rect(15.5, top, 16.5, 14.4), "low")])


def shapes(lanes: list) -> list[tuple]:
    """Each lane as (long, strips, its box's short and long side)."""
    out = []
    for corners, long in set(lanes):
        xs = [c for cs in corners for c in cs[0::2]]
        ys = [c for cs in corners for c in cs[1::2]]
        w, h = sorted((round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)))
        out.append((long, len(corners), w, h))
    return sorted(out)


def shape(d: dict, monkeypatch: pytest.MonkeyPatch) -> tuple:
    value, _, lanes = read(d, monkeypatch)
    return value, shapes(lanes)


HALL = [(True, 1, 1.6, 12.8)]  # a 1.6 m hall split at x 14: its left lane, then its right one
CASES = {
    "side-entrance-4.00": (make(side_entrance(4.0)), (1, [(True, 2, 1.6, 37.6)])),
    "side-entrance-4.04": (make(side_entrance(4.04)), (1, [(True, 2, 1.6, 37.6)])),
    "side-entrance-4.05": (make(side_entrance(4.05)), (2, HALL + [(True, 1, 1.6, 20.35)])),
    "side-entrance-4.06": (make(side_entrance(4.06)), (2, HALL + [(True, 1, 1.6, 20.34)])),
    "side-entrance-4.10": (make(side_entrance(4.1)), (2, HALL + [(True, 1, 1.6, 20.3)])),
    "street-1.90": (make(street(1.9, False)[0]), (3, [(True, 2, 1.6, 37.6)])),
    "street-1.94": (make(street(1.94, False)[0]), (3, [(True, 2, 1.6, 37.6)])),
    "street-1.95": (make(street(1.95, False)[0]), (2, HALL + [(True, 1, 1.6, 22.45)])),
    "street-1.96": (make(street(1.96, False)[0]), (2, HALL + [(True, 1, 1.6, 22.44)])),
    "street-2.00": (make(street(2.0, False)[0]), (2, HALL + [(True, 1, 1.6, 22.4)])),
    **{
        f"resume-{off:+.2f}": (resume(off), (2, [(True, 1, 0.7, 0.8)]))
        for off in (-0.1, -0.14, -0.15, 0.1, 0.14, 0.15)
    },
    **{
        f"resume-{off:+.2f}": (resume(off), (1, [(False, 1, 0.7, 0.8)]))
        for off in (-0.16, -0.2, 0.16, 0.2)
    },
    **{
        f"past-opening-{w:.2f}": (wide(w), (0, [(w < 4.05, 1, 0.7, 0.8)]))
        for w in (4.0, 4.04, 4.05, 4.06, 4.1)
    },
    **{
        f"fence-ahead-{a:.2f}": (fenced(a), (1, [(True, n, 1.6, 37.6)]))
        for a, n in ((0.04, 3), (0.05, 4), (0.06, 4), (0.1, 4))
    },
    **{
        f"cut-{top:.2f}": (strip(top), (1, [(True, 1, 0.6, 5.5), (True, 1, 0.6, 5.5)]))
        for top in (13.25, 13.26, 13.3)
    },
}


def variants(d: dict, key: str) -> dict[str, dict]:
    """Turned, drawn in reverse and shifted, and each of those (and the drawing) nudged 1-3 ulps."""
    lay = Layout.model_validate(d)
    out = {"drawn": d}
    for name, f in (("turned", turned), ("reversed", reversed_drawing), ("shifted", shifted)):
        out[name] = f(lay).model_dump(mode="json")
    for name, v in list(out.items()):
        for k in range(3):
            out[f"{name}~{k}"] = on_sheet(v, random.Random(f"{key}-{name}-{k}"))
    return out


@pytest.mark.parametrize("key", list(CASES))
def test_an_exact_limit_reads_as_written_turned_reversed_shifted_and_nudged(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    d, want = CASES[key]
    for name, v in variants(d, key).items():
        assert shape(v, monkeypatch) == want, name


# Each drawing moved across the map: positions where float decided the limit before, and one
# where it did not. "se": a 4.05 m room entrance in a hall's top wall; "st": a street open 1.95
# m on both sides; "rs": the door wall resuming exactly 0.15 m off its line; "c25": a low cover's
# edge exactly 0.05 m into a strip; "cw": a wall's face exactly 0.05 m into a strip.
MOVED = (
    [("se", a) for a in (3.0, 3.45, 4.4, 5.5, 6.75, 27.6, 28.45, 29.2, 10.0)]
    + [("st", a) for a in (3.0, 4.5, 14.8, 17.8, 20.3, 22.8, 25.35, 27.85, 10.0)]
    + [("rs", a) for a in (5.0, 8.15, 10.55, 12.9, 15.3, 19.3, 24.05, 28.8, 20.0)]
    + [("c25", a) for a in (7.78, 7.86, 7.94, 15.88, 15.9, 20.0)]
    + [("cw", a) for a in (7.78, 9.32, 10.9, 12.48, 14.14, 15.74, 18.6, 21.78, 20.0)]
)


def moved(tag: str, a: float) -> dict:
    if tag == "se":
        return make(
            [((1.0, 13.0), (a, 13.0)), ((round(a + 4.45, 2), 13.0), (39.0, 13.0))]
            + [((1.0, 15.0), (39.0, 15.0))]
        )
    if tag == "st":
        far = round(a + 2.35, 2)
        return make(
            [((1.0, y), (a, y)) for y in (13.0, 15.0)]
            + [((far, y), (39.0, y)) for y in (13.0, 15.0)]
        )
    if tag == "rs":
        walls = divider((10.7, 1.0), x=a)
        up = [w for w in walls if max(w[0][1], w[1][1]) <= 10.01]
        rest = [w for w in walls if w not in up]
        x, cx = round(a - 0.15, 2), round(a + 0.9, 2)
        crate = (rect(cx, 10.2, round(cx + 2, 2), 12.2), "full")
        return make(rest + [((x, p[1]), (x, q[1])) for p, q in up], [crate])
    if tag == "c25":
        full = (rect(10.0, round(a + 0.8, 2), 22.0, round(a + 2.0, 2)), "full")
        low = (rect(15.5, round(a + 0.25, 2), 16.5, round(a + 1.4, 2)), "low")
        return make([((10.0, a), (22.0, a))], [full, low])
    third = ((21.8, round(a + 0.05, 2)), (30.0, round(a + 0.05, 2)))
    return make(
        [((10.0, a), (22.0, a)), ((10.0, round(a + 1.0, 2)), (30.0, round(a + 1.0, 2))), third]
    )


@pytest.mark.parametrize("tag, a", MOVED, ids=[f"{t}-{a}" for t, a in MOVED])
def test_an_exact_limit_reads_the_same_anywhere_on_the_map(
    tag: str, a: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, lanes = read(moved(tag, a), monkeypatch)
    ways = shapes(lanes)
    if tag in ("se", "st"):
        assert len(set(lanes)) == 2, "the opening splits the hall"
    elif tag == "rs":
        assert (True, 1, 0.7, 0.8) in ways, "the wall resumes: the floor behind the door is a lane"
    elif tag == "c25":
        assert ways.count((True, 1, 0.6, 5.5)) == 2, "the low cover cuts the strip"
    else:
        ends = {
            round(max(s[0::2]), 6)
            for corners, _ in lanes
            for s in corners
            if abs(min(s[1::2]) - (a + 0.2)) < 1e-6 and abs(max(s[1::2]) - (a + 0.8)) < 1e-6
        }
        assert ends == {21.6}, "the third wall cuts the strip where it starts"


def lanes_of(key: str, monkeypatch: pytest.MonkeyPatch) -> set:
    _, _, lanes = read(drawn(key), monkeypatch)
    return {
        (tuple(tuple(round(c, 6) for c in s) for s in corners), long) for corners, long in lanes
    }


def test_a_door_wall_resuming_exactly_0_15_m_off_its_line_makes_the_floor_behind_a_lane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lanes = lanes_of("s670-0", monkeypatch)
    assert (((67.6, 23.1, 67.6, 25.0, 69.5, 23.1, 69.5, 25.0),), True) in lanes


def test_a_wall_face_exactly_0_05_m_into_a_strip_cuts_it(monkeypatch: pytest.MonkeyPatch) -> None:
    ends = {
        max(s[1::2])
        for corners, _ in lanes_of("s685-0", monkeypatch)
        for s in corners
        if sorted(set(s[0::2])) == [9.9, 10.9] and min(s[1::2]) == 44.9
    }
    assert ends == {45.95}
    flat = (43.55, 14.35, 43.55, 14.8, 43.55, 14.35, 43.55, 14.8)
    assert not any(flat in corners for corners, _ in lanes_of("s111-0", monkeypatch))


@pytest.mark.parametrize("key", ["s670-1", "s685-1", "s111-1", "i612-1"])
def test_maps_with_an_exact_limit_read_as_drawn_after_float_noise(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = drawn(key)
    assert read(on_sheet(d, random.Random(key)), monkeypatch) == read(d, monkeypatch)
