"""Rule 9's lanes and count are the same when a map moves by a few ulps: it reads the drawing."""

import math
import random

import pytest

from app.layout import Layout
from app.rules import passages
from app.rules import rule_passage_width as pw
from app.rules.base import run_rule
from tests.rule9_cases import CASES, OUTLINE
from tests.test_rule9_edge_noise import snapped
from tests.test_rules_sightlines import random_map

LANES = passages._lanes


def on_sheet(d: dict, rnd: random.Random) -> dict:
    """Every wall end, cover corner and marker moved 1 to 3 ulps, never off the sheet."""
    size = d["size_m"]

    def move(p):
        out = []
        for v, top in zip(p, size, strict=True):
            n = rnd.choice([-3, -2, -1, 1, 2, 3])
            if v <= 0 or v >= top:
                n = abs(n) if v <= 0 else -abs(n)
            for _ in range(abs(n)):
                v = math.nextafter(v, math.inf if n > 0 else -math.inf)
            out.append(v)
        return out

    d = {**d, "walls": [{**w, "a": move(w["a"]), "b": move(w["b"])} for w in d["walls"]]}
    d["covers"] = [{**c, "points": [move(p) for p in c["points"]]} for c in d["covers"]]
    d["markers"] = {k: move(v) for k, v in d["markers"].items()}
    return d


def drawn(key: str) -> dict:
    name = key.rsplit("-", 1)[0]
    if name[0] == "s" and name[1:].isdigit():
        return snapped(int(name[1:]))
    if name[0] == "i" and name[1:].isdigit():
        d = random_map(40, int(name[1:]), covers=12).model_dump(mode="json")
        d["markers"] = {"spawn_a": [30.0, 25.0], "spawn_b": [50.0, 35.0], "objective": [40.0, 30.0]}
        return d
    return next(c for c in CASES if c.id == name).layout().model_dump(mode="json")


def read(d: dict, monkeypatch: pytest.MonkeyPatch) -> tuple:
    """Rule 9's count and markers, and every lane as its strips' corners and whether it is long."""
    lanes = []

    def kept(chains, strips, index):
        out = LANES(chains, strips, index)
        for lane in out:
            corners = sorted(
                tuple(c for p in strips[m].corners() for c in p)
                for c in lane.members
                for m in chains[c].members
            )
            lanes.append((tuple(corners), lane.long))
        return out

    monkeypatch.setattr(passages, "_lanes", kept)
    result = run_rule(9, Layout.model_validate(d))
    return result.value, sorted(result.location), sorted(lanes)


# s382, s723: a lane beside an opening exactly 4.05 m wide; i161: a cover edge exactly 0.05 m
# into a strip; the corridor: walls whose ends tie on x, so an ulp reorders them and a strip's
# frame turns; the dead end: a wall of no length
@pytest.mark.parametrize(
    "key, count",
    [
        ("s382-1", 13),
        ("s382-2", 13),
        ("s723-2", 13),
        ("i161-2", 14),
        ("bend-walked-corridor-1.0-50cm-into-1", 1),
        ("bend-walked-corridor-1.0-50cm-into-2", 1),
        ("dead-end-box-3.0x1.0-2-1", 3),
        ("dead-end-box-3.0x1.0-2-2", 3),
    ],
)
def test_lanes_are_the_same_after_float_noise(
    key: str, count: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = drawn(key)
    plain = read(d, monkeypatch)
    noisy = read(on_sheet(d, random.Random(key)), monkeypatch)
    assert plain[0] == count
    assert noisy == plain


def test_a_sheet_whose_size_is_not_on_a_nanometre_reads_as_drawn() -> None:
    d = {
        "version": 1,
        "size_m": [39.9999999996, 30.0],
        "walls": [{"a": [5.0, 10.0], "b": [39.9999999996, 10.0]}],
        "covers": [],
        "markers": {"spawn_a": [3.0, 3.0], "spawn_b": [35.0, 25.0], "objective": [20.0, 20.0]},
    }
    result = run_rule(9, Layout.model_validate(d))  # as main: the slit by the open left edge
    assert (result.value, result.location) == (1, [(4.0, 10.0)])


def test_markers_are_the_drawn_readings_when_rounding_moves_the_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # a 1.2 m door and a 1.4 m slit, every end off the nanometre grid
    k = 1e-11
    walls = [((1.0, 13.0), (14.0 + k, 13.0)), ((15.2 + 3 * k, 13.0), (39.0, 13.0 - k))]
    walls += [((20.0 - k, 13.0), (20.0 - k, 20.6 + k)), ((20.0, 22.0 + 7 * k), (20.0, 29.0))]
    d = {
        "version": 1,
        "size_m": [40.0, 30.0],
        "walls": [{"a": list(a), "b": list(b)} for a, b in OUTLINE + walls],
        "covers": [],
        "markers": {"spawn_a": [3.0, 3.0], "spawn_b": [37.0, 27.0], "objective": [10.0, 2.0]},
    }
    plain = run_rule(9, Layout.model_validate(d))
    monkeypatch.setattr(pw, "_as_drawn", lambda ctx: ctx)
    raw = run_rule(9, Layout.model_validate(d))
    assert plain.value == raw.value == 2
    assert plain.location == raw.location
