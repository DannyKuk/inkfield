"""A wall end as far from two sides of the fence's line closes to each, turned or mirrored."""

import random

import pytest

from app.layout import Layout
from app.rules.base import run_rule
from app.rules.border import open_edges
from tests.test_border_noise import u_open_at_the_top
from tests.test_map_area import loose_outline
from tests.test_rule9_edge_noise import nudged
from tests.test_rule9_edge_noise import snapped as snapped_map
from tests.test_rules_sightlines import random_map

pytestmark = pytest.mark.real_stages


def mirrored(d: dict) -> dict:
    """Left and right swapped on the sheet."""
    w = d["size_m"][0]
    return moved(d, lambda p: [w - p[0], p[1]], d["size_m"])


def turned(d: dict) -> dict:
    """Turned on the sheet's diagonal: x and y swapped, so top and left trade places."""
    return moved(d, lambda p: [p[1], p[0]], d["size_m"][::-1])


def moved(d: dict, f, size) -> dict:
    return {
        **d,
        "size_m": list(size),
        "walls": [{"a": f(w["a"]), "b": f(w["b"])} for w in d["walls"]],
        "covers": [{**c, "points": [f(p) for p in c["points"]]} for c in d["covers"]],
        "markers": {k: f(v) for k, v in d["markers"].items()},
    }


def with_end(d: dict, old: list, new: list) -> dict:
    swap = lambda p: new if list(p) == old else p  # noqa: E731
    return {**d, "walls": [{"a": swap(w["a"]), "b": swap(w["b"])} for w in d["walls"]]}


def points(d: dict) -> set:
    return {
        (round(x, 2), round(y, 2))
        for e in open_edges(Layout.model_validate(d))
        for x, y in e.points
    }


def back(found: set, way: str, d: dict) -> set:
    """Points read on a turned or mirrored drawing, put back the way `d` was drawn."""
    steps = way.split("+") if way else []
    widths = [drawn(d, "+".join(steps[:k]))["size_m"][0] for k in range(len(steps))]
    for w, width in reversed(list(zip(steps, widths, strict=True))):
        if w == "mirrored":
            found = {(round(width - x, 2), y) for x, y in found}
        else:
            found = {(y, x) for x, y in found}
    return found


def drawn(d: dict, way: str) -> dict:
    for w in way.split("+") if way else []:
        d = turned(d) if w == "turned" else mirrored(d)
    return d


def same_under_nudges(d: dict, key: str) -> None:
    plain = Layout.model_validate(d)
    edges, r9 = open_edges(plain), run_rule(9, plain)
    for k in range(3):
        noisy = Layout.model_validate(nudged(d, random.Random(f"{key}-{k}")))
        assert open_edges(noisy) == edges
        r = run_rule(9, noisy)
        assert (r.value, sorted(r.location)) == (r9.value, sorted(r9.location))


# r43: end (77.84, 3.89) of a wall from the right line, 1.66 m from the top and the right
R43 = random_map(40, 43, covers=12).model_dump(mode="json")
CORNER = u_open_at_the_top(((38.0, 5.0), (36.0, 4.0)))  # end (36, 4), 2 m from the top and right


@pytest.mark.parametrize("way", ["", "mirrored", "turned", "turned+mirrored", "mirrored+turned"])
def test_r43_seals_its_corner_every_way_round(way) -> None:
    d = drawn(R43, way)
    found = back(points(d), way, R43)
    assert (77.84, 3.89) in found  # the fence runs to the end and closes to the top
    assert (79.5, 4.75) not in found  # not round the corner into the pocket
    assert found == points(R43)
    r9 = run_rule(9, Layout.model_validate(d))
    assert (77.8, 3.1) not in back({tuple(p) for p in r9.location}, way, R43)  # no gap into it
    assert way or r9.value == 14
    same_under_nudges(d, f"r43-{way}")


@pytest.mark.parametrize("way", ["", "mirrored", "turned", "turned+mirrored", "mirrored+turned"])
def test_the_corner_tie_seals_every_way_round(way) -> None:
    d = drawn(CORNER, way)
    found = back(points(d), way, CORNER)
    assert found == {(2.15, 2.0), (35.95, 2.0), (36.0, 4.0)}
    assert run_rule(9, Layout.model_validate(d)).value == 1  # the 0.6 m gap beside the pocket
    same_under_nudges(d, f"corner-{way}")


# an end just off the tie closes to the nearer side alone: the top seals, the right doesn't
@pytest.mark.parametrize(
    ("base", "old", "new", "sealed"),
    [
        (R43, [77.84, 3.89], [77.83, 3.89], True),
        (R43, [77.84, 3.89], [77.85, 3.89], False),
        (CORNER, [36.0, 4.0], [35.99, 4.0], True),
        (CORNER, [36.0, 4.0], [36.0, 3.99], True),
        (CORNER, [36.0, 4.0], [36.01, 4.0], False),
        (CORNER, [36.0, 4.0], [36.0, 4.01], False),
        (CORNER, [36.0, 4.0], [35.999998, 4.0], True),
        (CORNER, [36.0, 4.0], [36.000002, 4.0], False),
    ],
)
def test_an_end_just_off_the_tie_closes_to_the_nearer_side(base, old, new, sealed) -> None:
    d = with_end(base, old, new)
    end = (round(new[0], 2), round(new[1], 2))
    assert (end in points(d)) == sealed
    same_under_nudges(d, f"off-{new}")


def test_an_end_whose_foot_is_on_its_own_wall_closes_to_the_other_side() -> None:
    d = snapped_map(408)  # end (6.05, 55.7) of a wall on the bottom line, 3.45 m from the left too
    layout = Layout.model_validate(d)
    assert (6.05, 55.7) in points(d)
    assert run_rule(9, layout).value == 8
    same_under_nudges(d, "s408")


def test_an_end_whose_two_closings_both_cut_ground_off_keeps_both() -> None:
    layout = loose_outline(299)  # end (11.9, 45.55) of a stroke from the line's corner
    d = layout.model_dump(mode="json")
    alone = [e for e in open_edges(layout) if len(e.points) == 2 and (11.9, 45.55) in e.points]
    assert len(alone) == 2
    assert run_rule(9, layout).value == 3
    same_under_nudges(d, "loose299")
