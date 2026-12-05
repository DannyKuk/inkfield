"""Rule 9: a cover whose body stands in a strip's middle band cuts the strip."""

import random

import pytest

from app.layout import Layout
from app.rules.gaps import build_index, obstacles
from app.rules.passages import _polygon_ids
from tests.rule9_cases import OUTLINE, SPAWNS, rect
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


def strip(top: float, bottom: float = 14.4, length: float = 12.0) -> dict:
    """A 0.6 m strip between a wall (face y 13.2) and a full cover (top 13.8), `length` m long,
    and a low cover across it from y `top` to `bottom` (14.4: down into the full cover)."""
    x1 = 10.0 + length
    lx0, lx1 = (15.5, 16.5) if length > 3 else (11.3, 12.0)
    full = (rect(10.0, 13.8, x1, 15.0), "full")
    return make([((10.0, 13.0), (x1, 13.0))], [full, (rect(lx0, top, lx1, bottom), "low")])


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


CUT = (1, [(True, 1, 0.6, 5.5), (True, 1, 0.6, 5.5)])  # two 5.5 m lanes either side of the cover
SHORT = (1, [(False, 1, 0.5, 0.6), (False, 1, 0.6, 1.3)])  # the 2.5 m strip in two short pieces
HAND = {
    **{f"cut-{t:.2f}": (strip(t), CUT) for t in (13.21, 13.24, 13.25, 13.26, 13.3)},
    **{f"free-{t:.2f}": (strip(t, round(27.0 - t, 2)), CUT) for t in (13.21, 13.24, 13.26)},
    "short-cut-13.24": (strip(13.24, length=2.5), SHORT),
    "short-cut-13.26": (strip(13.26, length=2.5), SHORT),
    "short-one-13.76": (strip(13.76, length=2.5), (1, [(True, 2, 0.6, 2.5)])),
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


@pytest.mark.parametrize("key", list(HAND))
def test_a_cover_across_a_strip_reads_as_drawn_turned_reversed_shifted_and_nudged(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    d, want = HAND[key]
    for name, v in variants(d, key).items():
        assert shape(v, monkeypatch) == want, name


@pytest.mark.parametrize("top", [13.74, 13.75, 13.76])
def test_a_cover_reaching_in_from_one_side_leaves_one_lane(
    top: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a low cover reaching up from the full cover 0.06, 0.05 or 0.04 m into the strip: the floor
    # beside it carries the 12 m lane on, whether or not it is cut into pieces there
    for name, v in variants(strip(top), f"one-{top}").items():
        value, ways = shape(v, monkeypatch)
        assert (value, [(long, w, h) for long, _, w, h in ways]) == (1, [(True, 0.6, 12.0)]), name


# the 0.6 m strip and the low cover 0.04 m (c24) and exactly 0.05 m (c25) from the wall's face,
# moved down the map
MOVED = [("c24", y) for y in (3.0, 7.78, 11.5, 15.88, 20.0, 24.0)]
MOVED += [("c25", y) for y in (7.78, 7.86, 7.94, 15.88, 15.9)]


@pytest.mark.parametrize("tag, y0", MOVED, ids=[f"{t}-{y}" for t, y in MOVED])
def test_a_cover_across_a_strip_cuts_it_anywhere_on_the_map(
    tag: str, y0: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    top = 0.24 if tag == "c24" else 0.25
    full = (rect(10.0, round(y0 + 0.8, 2), 22.0, round(y0 + 2.0, 2)), "full")
    low = (rect(15.5, round(y0 + top, 2), 16.5, round(y0 + 1.4, 2)), "low")
    _, _, lanes = read(make([((10.0, y0), (22.0, y0))], [full, low]), monkeypatch)
    assert shapes(lanes).count((True, 1, 0.6, 5.5)) == 2


def test_a_low_cover_filling_a_narrow_strip_leaves_no_lane_through_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # s161: a low cover fills a 0.5 m strip between a wall and a full cover; s312: a low cover
    # blocks a 0.85 m corridor. Each lost the lane that ran on under the cover: a marker fewer
    # (s161 also loses a nook marker to the shut narrow places)
    assert read(drawn("s161-0"), monkeypatch)[0] == 16
    assert read(drawn("s312-0"), monkeypatch)[0] == 11


def test_every_solid_edge_has_its_polygon_or_none() -> None:
    d = strip(13.24)
    d["walls"].append({"a": [5.0, 20.0], "b": [25.0, 20.0]})
    d["covers"].append({"points": rect(8.0, 20.2, 18.0, 20.6), "height": "low", "fence": True})
    index = build_index(obstacles(Layout.model_validate(d)))
    ids = _polygon_ids(index)
    own = index.solid_table[0]
    assert len(ids) == len(own)
    assert any(index.items[n].shapes for n in own)  # the fence stands along its wall
    for n, k in zip(own, ids, strict=True):
        parts = index.solids[n]
        if not index.items[n].shapes:
            assert (k >= 0) == (parts[0].polygon is not None)
    walls_with_fence = [r for r, n in enumerate(own) if index.items[n].shapes]
    assert {ids[r] >= 0 for r in walls_with_fence} == {True, False}  # its runs and its outline
