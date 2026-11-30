import copy
import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.layout import (
    MAX_ALL_COVER_POINTS,
    MAX_COVER_POINTS,
    MAX_COVERS,
    MAX_OUTSIDE,
    MAX_WALLS,
    SHOWN_PROBLEMS,
    Cover,
    Layout,
    layout_schema,
    over_a_cap,
)
from scripts.export_layout_schema import SCHEMA_PATH
from scripts.spike_to_layout import build_all, fixture_text

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_NAMES = ["digital-sketch", "paper-sketch"]

# design.md section 5, verbatim
DESIGN_EXAMPLE = {
    "version": 1,
    "size_m": [80.0, 60.0],
    "walls": [{"a": [12.0, 14.5], "b": [61.0, 18.0]}],
    "covers": [
        {"points": [[20.0, 15.0], [24.0, 15.0], [24.0, 19.0], [20.0, 19.0]], "height": "low"}
    ],
    "markers": {"spawn_a": [18.1, 25.9], "spawn_b": [46.7, 18.9], "objective": [44.3, 29.3]},
    "theme": None,
    "outside": [],
}


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.layout.json").read_text())


def invalid(**changes) -> dict:
    """The design example with some top-level keys replaced (or removed when set to ..)."""
    data = copy.deepcopy(DESIGN_EXAMPLE)
    for key, value in changes.items():
        if value is ...:
            del data[key]
        else:
            data[key] = value
    return data


def test_design_example_is_valid() -> None:
    layout = Layout.model_validate(DESIGN_EXAMPLE)
    assert layout.size_m == (80.0, 60.0)
    assert layout.covers[0].height == "low"
    assert layout.theme is None


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_fixture_round_trip(name: str) -> None:
    data = load(name)
    layout = Layout.model_validate(data)
    assert layout.model_dump(mode="json") == data
    assert Layout.model_validate_json(layout.model_dump_json()) == layout


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_fixture_has_geometry(name: str) -> None:
    layout = Layout.model_validate(load(name))
    assert layout.size_m[0] == 80.0
    assert len(layout.walls) > 10
    assert len(layout.covers) >= 2


def test_fixtures_match_conversion_of_spike_output() -> None:
    """The committed fixtures are what scripts/spike_to_layout.py makes (no hand edits)."""
    built = build_all()
    assert set(built) == set(SAMPLE_NAMES)
    for name, layout in built.items():
        assert (FIXTURES / f"{name}.layout.json").read_text() == fixture_text(layout)


def test_schema_file_is_current() -> None:
    assert json.loads(SCHEMA_PATH.read_text()) == layout_schema()


def test_schema_describes_the_contract() -> None:
    schema = layout_schema()
    assert set(schema["properties"]) == {
        "version",
        "size_m",
        "walls",
        "covers",
        "markers",
        "theme",
        "outside",
    }
    assert "outside" not in schema["required"]  # optional: older layouts load unchanged
    assert schema["$defs"]["Cover"]["properties"]["height"]["enum"] == ["low", "full"]
    assert schema["$defs"]["Cover"]["properties"]["fence"]["default"] is False
    assert "fence" not in schema["$defs"]["Cover"]["required"]
    assert schema["$defs"]["Markers"]["required"] == ["spawn_a", "spawn_b", "objective"]


@pytest.mark.parametrize("marker", ["spawn_a", "spawn_b", "objective"])
def test_missing_marker_is_rejected(marker: str) -> None:
    markers = {k: v for k, v in DESIGN_EXAMPLE["markers"].items() if k != marker}
    with pytest.raises(ValidationError, match=marker):
        Layout.model_validate(invalid(markers=markers))


def test_markers_missing_entirely_is_rejected() -> None:
    with pytest.raises(ValidationError, match="markers"):
        Layout.model_validate(invalid(markers=...))


def test_two_of_one_marker_is_rejected() -> None:
    markers = {**DESIGN_EXAMPLE["markers"], "spawn_a": [[18.1, 25.9], [20.0, 20.0]]}
    with pytest.raises(ValidationError, match="spawn_a"):
        Layout.model_validate(invalid(markers=markers))


def test_extra_marker_key_is_rejected() -> None:
    markers = {**DESIGN_EXAMPLE["markers"], "spawn_c": [30.0, 30.0]}
    with pytest.raises(ValidationError, match="spawn_c"):
        Layout.model_validate(invalid(markers=markers))


@pytest.mark.parametrize(
    ("where", "point"),
    [
        ("walls[0].b", [81.0, 10.0]),
        ("walls[0].a", [-0.1, 10.0]),
        ("covers[0].points[2]", [24.0, 60.5]),
        ("markers.objective", [44.3, -1.0]),
        ("outside[0]", [80.5, 10.0]),
    ],
)
def test_point_outside_size_is_rejected(where: str, point: list[float]) -> None:
    data = invalid()
    if where.startswith("walls"):
        data["walls"][0][where[-1]] = point
    elif where.startswith("covers"):
        data["covers"][0]["points"][2] = point
    elif where.startswith("outside"):
        data["outside"] = [point]
    else:
        data["markers"]["objective"] = point
    with pytest.raises(ValidationError, match=r"outside the map") as err:
        Layout.model_validate(data)
    assert where in str(err.value)


def test_point_on_the_edge_is_allowed() -> None:
    data = invalid()
    data["walls"][0]["b"] = [80.0, 60.0]
    data["walls"][0]["a"] = [0.0, 0.0]
    Layout.model_validate(data)


@pytest.mark.parametrize("height", ["medium", "LOW", "", None, 1])
def test_bad_height_is_rejected(height: object) -> None:
    data = invalid()
    data["covers"][0]["height"] = height
    with pytest.raises(ValidationError, match="height"):
        Layout.model_validate(data)


def test_missing_height_is_rejected() -> None:
    data = invalid()
    del data["covers"][0]["height"]
    with pytest.raises(ValidationError, match="height"):
        Layout.model_validate(data)


def test_cover_needs_three_points() -> None:
    data = invalid()
    data["covers"][0]["points"] = [[20.0, 15.0], [24.0, 15.0]]
    with pytest.raises(ValidationError, match="covers"):
        Layout.model_validate(data)


@pytest.mark.parametrize(
    "size", [[0.0, 60.0], [80.0, -1.0], [80.0], [80.0, 60.0, 3.0], [250.1, 60.0], [80.0, 1500.0]]
)
def test_bad_size_is_rejected(size: list[float]) -> None:
    with pytest.raises(ValidationError, match="size_m"):
        Layout.model_validate(invalid(size_m=size))


def test_a_map_of_250_m_a_side_is_the_largest() -> None:
    Layout.model_validate(invalid(size_m=[250.0, 250.0]))


def set_at(path: tuple, value: object) -> dict:
    """A copy of the valid design example with the value at `path` replaced."""
    data = copy.deepcopy(DESIGN_EXAMPLE)
    target = data
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    return data


def error_locations(data: dict, *, as_json: bool) -> list[tuple]:
    with pytest.raises(ValidationError) as err:
        if as_json:
            Layout.model_validate_json(json.dumps(data))  # writes NaN / Infinity as JS literals
        else:
            Layout.model_validate(data)
    return [e["loc"] for e in err.value.errors()]


# Where a bad number can sit, with the error location pydantic should report for it.
NUMBER_PLACES = [
    (("size_m", 0), ("size_m", 0)),
    (("size_m", 1), ("size_m", 1)),
    (("walls", 0, "a", 0), ("walls", 0, "a", 0)),
    (("walls", 0, "b", 1), ("walls", 0, "b", 1)),
    (("covers", 0, "points", 2, 0), ("covers", 0, "points", 2, 0)),
    (("markers", "objective", 1), ("markers", "objective", 1)),
]


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize(("path", "loc"), NUMBER_PLACES)
def test_non_finite_numbers_are_rejected(
    path: tuple, loc: tuple, bad: float, as_json: bool
) -> None:
    # Otherwise complete, valid layout: the only fault is the one number.
    assert error_locations(set_at(path, bad), as_json=as_json) == [loc]


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("bad", ["12.0", True, False, None, [1.0]])
@pytest.mark.parametrize(("path", "loc"), NUMBER_PLACES)
def test_numbers_are_not_coerced(path: tuple, loc: tuple, bad: object, as_json: bool) -> None:
    """Strings, booleans and the like are never read as metres (the schema says number)."""
    assert error_locations(set_at(path, bad), as_json=as_json) == [loc]


@pytest.mark.parametrize("as_json", [False, True])
def test_whole_numbers_are_valid_metres(as_json: bool) -> None:
    data = set_at(("walls", 0, "a"), [12, 14])
    data["size_m"] = [80, 60]
    layout = (
        Layout.model_validate_json(json.dumps(data)) if as_json else Layout.model_validate(data)
    )
    assert layout.walls[0].a == (12.0, 14.0)
    assert layout.size_m == (80.0, 60.0)


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("bad", [True, False, 1.0, "1", 2, None])
def test_version_must_be_the_integer_one(bad: object, as_json: bool) -> None:
    assert error_locations(set_at(("version",), bad), as_json=as_json) == [("version",)]


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("bad", [True, 1, ["low"]])
def test_height_and_theme_are_not_coerced(bad: object, as_json: bool) -> None:
    assert error_locations(set_at(("covers", 0, "height"), bad), as_json=as_json) == [
        ("covers", 0, "height")
    ]
    assert error_locations(set_at(("theme",), bad), as_json=as_json) == [("theme",)]


def test_a_fence_flag_is_optional_and_only_written_when_true() -> None:
    plain = Layout.model_validate(DESIGN_EXAMPLE)
    assert plain.covers[0].fence is False
    assert "fence" not in plain.model_dump_json()  # layouts without fences stay byte-equal
    fenced = Layout.model_validate(set_at(("covers", 0, "fence"), True))
    assert fenced.covers[0].fence is True
    assert fenced.model_dump(mode="json")["covers"][0]["fence"] is True
    assert Layout.model_validate_json(fenced.model_dump_json()) == fenced
    explicit = Layout.model_validate(set_at(("covers", 0, "fence"), False))
    assert explicit.model_dump(mode="json") == plain.model_dump(mode="json")


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("bad", [1, 0, "true", None])
def test_the_fence_flag_is_not_coerced(bad: object, as_json: bool) -> None:
    assert error_locations(set_at(("covers", 0, "fence"), bad), as_json=as_json) == [
        ("covers", 0, "fence")
    ]


def test_unknown_version_and_extra_keys_are_rejected() -> None:
    with pytest.raises(ValidationError, match="version"):
        Layout.model_validate(invalid(version=2))
    with pytest.raises(ValidationError, match="stray"):
        Layout.model_validate(invalid(stray=1))


def square(x: float, y: float) -> dict:
    return {"points": [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]], "height": "low"}


def ring(n: int) -> dict:
    """A cover with n corners round (40, 30)."""
    turn = [2 * math.pi * i / n for i in range(n)]
    return {"points": [[40 + 5 * math.cos(t), 30 + 5 * math.sin(t)] for t in turn], "height": "low"}


AT_THE_CAPS = [
    ("walls", [{"a": [1.0, 1.0], "b": [2.0, 2.0]}] * MAX_WALLS),
    ("covers", [square(1 + i % 50, 1 + i // 50 * 2) for i in range(MAX_COVERS)]),
    ("covers", [ring(MAX_COVER_POINTS)]),
    ("covers", [ring(MAX_COVER_POINTS)] * (MAX_ALL_COVER_POINTS // MAX_COVER_POINTS)),
    ("outside", [[1.0, 1.0]] * MAX_OUTSIDE),
]


@pytest.mark.parametrize(("key", "value"), AT_THE_CAPS)
def test_a_layout_at_the_caps_is_valid(key: str, value: list) -> None:
    Layout.model_validate(invalid(**{key: value}))


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize(
    ("key", "value", "loc", "message"),
    [
        ("walls", [{"a": [1.0, 1.0], "b": [2.0, 2.0]}] * (MAX_WALLS + 1), ("walls",), "walls"),
        ("covers", [square(1, 1)] * (MAX_COVERS + 1), ("covers",), "covers"),
        ("covers", [ring(MAX_COVER_POINTS + 1)], ("covers", 0, "points"), "points in a cover"),
        ("covers", [square(1, 1)] * 99 + [ring(5)], ("covers",), "cover points in all"),
        ("outside", [[1.0, 1.0]] * (MAX_OUTSIDE + 1), ("outside",), "outside points"),
    ],
)
def test_over_a_cap_is_refused_where_it_is(
    key: str, value: list, loc: tuple, message: str, as_json: bool
) -> None:
    data = invalid(**{key: value})
    with pytest.raises(ValidationError, match=message):
        Layout.model_validate_json(json.dumps(data)) if as_json else Layout.model_validate(data)
    assert error_locations(data, as_json=as_json) == [loc]


def test_an_over_the_cap_list_is_refused_before_its_items_are_read() -> None:
    junk = [{"a": "not a point", "stray": 1}] * 50_000  # each item would be an error of its own
    data = invalid(walls=junk, covers=junk, outside=junk)
    assert error_locations(data, as_json=True) == [("walls",), ("covers",), ("outside",)]
    with pytest.raises(ValidationError) as err:
        Layout.model_validate_json(json.dumps(data))
    assert len(str(err.value)) < 1000


def test_many_points_outside_the_map_make_a_short_error() -> None:
    far = {"a": [900.0, 900.0], "b": [901.0, 901.0]}
    with pytest.raises(ValidationError) as err:
        Layout.model_validate(invalid(walls=[far] * MAX_WALLS))
    message = err.value.errors()[0]["msg"]
    assert message.count("is outside the map") == SHOWN_PROBLEMS
    assert message.endswith(f"and {2 * MAX_WALLS - SHOWN_PROBLEMS} more")


def test_over_a_cap_says_what_and_the_most() -> None:
    cover = Cover.model_validate(square(1, 1))
    assert over_a_cap([None] * MAX_WALLS, [cover] * MAX_COVERS) is None
    too_many = over_a_cap([None] * (MAX_WALLS + 1), [])
    assert too_many == f"{MAX_WALLS + 1} walls, and a map can have at most {MAX_WALLS}"
    assert "covers" in over_a_cap([], [cover] * (MAX_COVERS + 1))
    wavy = Cover.model_construct(points=[(1.0, 1.0)] * (MAX_COVER_POINTS + 1), height="low")
    assert "corners on one cover" in over_a_cap([], [wavy])
    assert "cover corners in all" in over_a_cap([], [cover] * 99 + [Cover.model_validate(ring(5))])


@pytest.mark.parametrize("name", [*SAMPLE_NAMES, "planted-no-cover-a", "planted-x-near-b"])
def test_the_caps_are_well_above_the_samples(name: str) -> None:
    layout = Layout.model_validate(load(name))
    points = [len(c.points) for c in layout.covers]
    assert len(layout.walls) * 5 <= MAX_WALLS
    assert len(layout.covers) * 5 <= MAX_COVERS
    assert max(points) * 5 <= MAX_COVER_POINTS
    assert sum(points) * 5 <= MAX_ALL_COVER_POINTS
    assert len(layout.outside) * 5 <= MAX_OUTSIDE
