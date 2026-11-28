import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.layout import Layout, layout_schema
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


def test_unknown_version_and_extra_keys_are_rejected() -> None:
    with pytest.raises(ValidationError, match="version"):
        Layout.model_validate(invalid(version=2))
    with pytest.raises(ValidationError, match="stray"):
        Layout.model_validate(invalid(stray=1))
