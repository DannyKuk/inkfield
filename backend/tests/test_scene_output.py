"""Scene output: .glb + preview within the time budget, and the .glb footprints match the layout.

These tests run a real Blender and are skipped when there is none (CI has no Blender).
"""

import fcntl
import json
import os
import re
import struct
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.fixes.fences import AddBorder, AddFence, add_border, add_fence
from app.layout import Layout
from app.rules.border import open_edges
from app.rules.config import load_config
from app.rules.grid import WALL_THICKNESS_M, Grid
from app.rules.map_area import map_area, open_gaps
from app.scene.build import build_in_blender, scene_spec
from app.scene.runner import BlenderNotFound, find_blender
from app.scene.themes import THEMES
from tests.record_scene_dressing import dress_sample
from tests.replay import replay_settings

FIXTURES = Path(__file__).parent / "fixtures"
BARRIERS = {"barrier"}  # invisible parts on an opening: outside every drawn shape
COLLISION_ONLY = BARRIERS | {"fence"}  # a fence's hidden block is its drawn footprint
LAYOUT_SOLID = {"floor", "wall", "low_cover", "container"}
PROP_SOLID = {"crate", "barrel", "sandbag", "rock", "lamp_pole"}
PROP_LOOK_ONLY = {"crate_strap", "barrel_band", "lamp_base", "lamp_arm", "lamp_light"}
SAMPLES = ["paper-sketch", "digital-sketch", "concave-covers", "fenced-paper"]
TOLERANCE_M = 0.05
BUDGET_S = 5.0

pytestmark = pytest.mark.blender

CONCAVE_COVERS = {
    "version": 1,
    "size_m": [60, 40],
    "walls": [{"a": [2, 2], "b": [58, 2]}, {"a": [58, 2], "b": [30, 38]}],
    "covers": [
        {"points": [[10, 10], [20, 10], [20, 13], [13, 13], [13, 25], [10, 25]], "height": "full"},
        {"points": [[30, 10], [42, 10], [30, 13]], "height": "full"},
        {"points": [[40, 20], [41, 20], [41, 30], [48, 30], [48, 31], [40, 31]], "height": "low"},
    ],
    "markers": {"spawn_a": [5, 35], "spawn_b": [55, 35], "objective": [30, 20]},
}


def load_layout(sample: str) -> Layout:
    if sample == "concave-covers":
        return Layout.model_validate(CONCAVE_COVERS)
    if sample == "fenced-paper":  # the gap's fence and the open edge's border, both approved
        layout = load_layout("paper-sketch")
        grid, config = Grid.from_layout(layout), load_config()
        off_map = ~map_area(layout, grid, config)
        gaps = open_gaps(layout, grid, off_map, config["map_area"]["max_gap_m"])
        (edge,) = open_edges(layout, config)
        layout = add_fence(layout, AddFence(a=gaps[0][0], b=gaps[0][1]))
        return add_border(layout, AddBorder(points=list(edge.points), ring=edge.ring))
    return Layout.model_validate_json((FIXTURES / f"{sample}.layout.json").read_text())


@pytest.fixture(scope="module")
def blender():
    try:
        find_blender()
    except BlenderNotFound as e:
        pytest.skip(f"Blender not found: {e}")


@pytest.fixture(scope="module")
def built(blender, tmp_path_factory):
    """Build each (sample, theme) once: {(sample, theme): (glb, preview, seconds)}.

    Under xdist the files sit in a folder every worker shares, so a build one worker did is read,
    not repeated, by the others."""
    base = tmp_path_factory.getbasetemp()
    out = base.parent / "scene-shared" if os.environ.get("PYTEST_XDIST_WORKER") else base
    out.mkdir(exist_ok=True)
    cache: dict = {}

    def get(sample: str, theme: str):
        key = (sample, theme)
        if key not in cache:
            glb, png = out / f"{sample}-{theme}.glb", out / f"{sample}-{theme}.png"
            took = out / f"{sample}-{theme}.seconds"
            with open(out / f"{sample}-{theme}.lock", "w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)  # one worker builds, the others wait for it
                if not took.exists():
                    start = time.monotonic()
                    build_in_blender(scene_spec(load_layout(sample), theme), glb, png)
                    took.write_text(str(time.monotonic() - start))
            cache[key] = (glb, png, float(took.read_text()))
        return cache[key]

    return get


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize("sample", SAMPLES)
@pytest.mark.serial
def test_glb_and_preview_come_out_within_five_seconds(built, sample, theme):
    glb, png, seconds = built(sample, theme)
    print(f"{sample} {theme}: {seconds:.2f} s")
    assert glb.read_bytes()[:4] == b"glTF"
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert png.stat().st_size > 10_000  # not a blank frame
    assert seconds < BUDGET_S


# -- reading the .glb ---------------------------------------------------------------------------

_DTYPES = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTH = {"SCALAR": 1, "VEC3": 3}


def _accessor(gltf, binary, index):
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    dtype, width = _DTYPES[acc["componentType"]], _WIDTH[acc["type"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    data = np.frombuffer(binary, dtype=dtype, count=acc["count"] * width, offset=start)
    return data.reshape(-1, width)


def _rotate(q, v):
    """Rotate row vectors by the quaternion (x, y, z, w)."""
    u, w = np.array(q[:3]), q[3]
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


def read_gltf(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    json_len = struct.unpack("<I", data[12:16])[0]
    gltf = json.loads(data[20 : 20 + json_len])
    bin_at = 20 + json_len
    return gltf, data[bin_at + 8 : bin_at + 8 + struct.unpack("<I", data[bin_at : bin_at + 4])[0]]


def base_name(name: str) -> str:
    """`wall_012-col` to `wall`; `barrier-colonly` to `barrier`."""
    return re.sub(r"(_\d+)?(-col|-colonly)?$", "", name)


def read_nodes(path: Path) -> list[tuple[str, np.ndarray]]:
    """Every mesh node as (base name, triangles (T, 3, 3) in glTF world space, y up)."""
    gltf, binary = read_gltf(path)
    nodes = []
    for node in gltf["nodes"]:
        if "mesh" not in node:
            continue
        assert "children" not in node and "matrix" not in node  # flat, as the exporter writes it
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            pos = _accessor(gltf, binary, prim["attributes"]["POSITION"]).astype(float)
            pos = pos * node.get("scale", [1, 1, 1])
            pos = _rotate(node.get("rotation", [0, 0, 0, 1]), pos) + node.get(
                "translation", [0] * 3
            )
            idx = _accessor(gltf, binary, prim["indices"]).ravel().astype(int)
            nodes.append((base_name(node["name"]), pos[idx].reshape(-1, 3, 3)))
    return nodes


def footprint(nodes, names) -> np.ndarray:
    """Triangles of the named nodes seen from above, in layout metres: (T, 3, 2)."""
    tris = [t[:, :, [0, 2]] for name, t in nodes if name in names]  # layout (x, y) = glTF (x, z)
    return np.concatenate(tris) if tris else np.zeros((0, 3, 2))


# -- distances ---------------------------------------------------------------------------------


def _seg_dist(p, a, b):
    """Distance from points p (N, 2) to segments a-b (each (M, 2)): (N, M)."""
    ab = b - a
    denom = np.maximum((ab**2).sum(-1), 1e-18)
    t = np.clip(((p[:, None, :] - a) * ab).sum(-1) / denom, 0, 1)
    return np.linalg.norm(p[:, None, :] - (a + t[..., None] * ab), axis=-1)


def _inside_polygon(p, poly):
    x, y = p[:, 0], p[:, 1]
    inside = np.zeros(len(p), bool)
    for (x1, y1), (x2, y2) in zip(poly, np.roll(poly, -1, axis=0), strict=True):
        crosses = (y1 > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            x_at = (x2 - x1) * (y - y1) / (y2 - y1) + x1
        inside ^= crosses & (x < x_at)
    return inside


def dist_to_polygons(p, polys) -> np.ndarray:
    """Distance from points to the union of polygons (0 inside)."""
    best = np.full(len(p), np.inf)
    for poly in polys:
        poly = np.asarray(poly, float)
        d = _seg_dist(p, poly, np.roll(poly, -1, axis=0)).min(axis=1)
        d[_inside_polygon(p, poly)] = 0
        best = np.minimum(best, d)
    return best


def dist_to_triangles(p, tris, chunk=400) -> np.ndarray:
    """Distance from points to the union of triangles (0 inside)."""
    out = np.empty(len(p))
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    v0, v1 = b - a, c - a
    det = v0[:, 0] * v1[:, 1] - v0[:, 1] * v1[:, 0]
    ok = np.abs(det) > 1e-12  # flat triangles (side faces) only count by their edges
    for i in range(0, len(p), chunk):
        q = p[i : i + chunk]
        edges = np.minimum.reduce([_seg_dist(q, a, b), _seg_dist(q, b, c), _seg_dist(q, c, a)])
        d = edges.min(axis=1)
        w = q[:, None, :] - a
        safe = np.where(ok, det, 1)
        u = (w[..., 0] * v1[:, 1] - w[..., 1] * v1[:, 0]) / safe
        v = (v0[:, 0] * w[..., 1] - v0[:, 1] * w[..., 0]) / safe
        d[((u >= 0) & (v >= 0) & (u + v <= 1) & ok).any(axis=1)] = 0
        out[i : i + chunk] = d
    return out


def sample_polygons(polys, boundary_step=0.05, grid=0.1) -> np.ndarray:
    """Points along every outline and on a grid inside every polygon."""
    pts = []
    for poly in polys:
        poly = np.asarray(poly, float)
        for a, b in zip(poly, np.roll(poly, -1, axis=0), strict=True):
            n = max(1, int(np.linalg.norm(b - a) / boundary_step))
            pts.append(a + (b - a) * (np.arange(n)[:, None] / n))
        lo, hi = poly.min(axis=0), poly.max(axis=0)
        gx, gy = np.meshgrid(np.arange(lo[0], hi[0], grid), np.arange(lo[1], hi[1], grid))
        g = np.column_stack([gx.ravel(), gy.ravel()])
        pts.append(g[_inside_polygon(g, poly)])
    return np.concatenate(pts)


def sticks_out(tris, polys) -> float:
    """How far (m) the .glb reaches outside the layout shapes."""
    if len(tris) == 0:
        return 0.0
    if not polys:
        return float("inf")
    pts = np.concatenate([tris.reshape(-1, 2), tris.mean(axis=1)])
    return float(dist_to_polygons(pts, polys).max())


def not_covered(tris, polys) -> float:
    """How far (m) from the .glb the layout shapes are at their worst point."""
    if not polys:
        return 0.0
    if len(tris) == 0:
        return float("inf")
    return float(dist_to_triangles(sample_polygons(polys), tris).max())


def wall_rect(wall, thickness):
    """A wall as drawn: a to b, `thickness` wide, reaching half a thickness past each end."""
    a, b = np.array(wall.a, float), np.array(wall.b, float)
    length = np.linalg.norm(b - a)
    if length < 0.05:
        return None
    u = (b - a) / length
    n = np.array([-u[1], u[0]]) * thickness / 2
    a, b = a - u * thickness / 2, b + u * thickness / 2
    return [a + n, b + n, b - n, a - n]


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize("sample", SAMPLES)
def test_wall_and_cover_footprints_match_the_layout_within_5_cm(built, sample, theme):
    layout = load_layout(sample)
    nodes = [n for n in read_nodes(built(sample, theme)[0]) if n[0] not in BARRIERS]
    walls = [r for w in layout.walls if (r := wall_rect(w, WALL_THICKNESS_M)) is not None]
    low = [c.points for c in layout.covers if c.height == "low"]
    full = [c.points for c in layout.covers if c.height == "full"]
    # Solid parts must fill the drawn shape; every part, decoration too, must stay inside it.
    kinds = {
        "walls": (walls, {"wall"}, {"wall", "trim", "rail"}),
        # a fence is a hidden block of its footprint and a railing, a stub piece a plain block
        "low cover": (
            low,
            {"low_cover", "fence"},
            {"low_cover", "fence", "fence_post", "fence_rail"},
        ),
        "full cover": (full, {"container"}, {"container", "roof"}),
    }
    errors = {}
    for kind, (polys, solid, everything) in kinds.items():
        errors[f"{kind} missing"] = not_covered(footprint(nodes, solid), polys)
        errors[f"{kind} outside"] = sticks_out(footprint(nodes, everything), polys)
    print(f"{sample} {theme}: " + ", ".join(f"{k} {v * 100:.1f} cm" for k, v in errors.items()))
    assert all(e <= TOLERANCE_M for e in errors.values()), errors


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize("sample", SAMPLES)
def test_cover_heights_match_the_theme(built, sample, theme):
    th = THEMES[theme]
    nodes = read_nodes(built(sample, theme)[0])
    for name, height in (
        ("low_cover", th.low_cover_height_m),
        ("fence", th.low_cover_height_m),
        ("fence_post", th.low_cover_height_m),
        ("container", th.full_cover_height_m),
    ):
        tops = [t[:, :, 1].max() for n, t in nodes if n == name]
        assert tops == pytest.approx([height] * len(tops), abs=TOLERANCE_M)


@pytest.mark.parametrize("sample", SAMPLES)
def test_solid_parts_end_in_col_and_every_node_name_is_unique(built, sample):
    gltf, _ = read_gltf(built(sample, "industrial")[0])
    names = [n["name"] for n in gltf["nodes"] if "mesh" in n]
    assert len(set(names)) == len(names)
    for name in names:
        solid = base_name(name) in LAYOUT_SOLID
        assert name.endswith("-col") == solid, name
        assert name.endswith("-colonly") == (base_name(name) in COLLISION_ONLY), name
    for marker in ("spawn_a", "spawn_b", "objective"):
        assert marker in names  # the viewer finds markers by name


def test_the_closed_gap_and_the_open_edge_have_invisible_barriers_on_their_lines_in_the_glb(
    built,
):
    layout = load_layout("paper-sketch")
    grid = Grid.from_layout(layout)
    config = load_config()
    gaps = open_gaps(layout, grid, ~map_area(layout, grid, config), config["map_area"]["max_gap_m"])
    edges = [seg for e in open_edges(layout, config) for seg in e.segments]
    # the 2.9 m bottom-left gap, then the top-left edge: down to wall 7's end and along the top
    assert len(gaps) == 1 and edges == [((8.4, 12.2), (8.4, 11.7)), ((8.4, 11.7), (23.0, 11.7))]
    lines = [*gaps, *edges]
    spec = [b for b in scene_spec(layout).primitives if b.name == "barrier"]
    assert len(spec) == len(lines)  # one each, none twice
    gltf, _ = read_gltf(built("paper-sketch", "industrial")[0])
    names = [n["name"] for n in gltf["nodes"] if "mesh" in n]
    assert sorted(n for n in names if n.endswith("-colonly")) == [
        "barrier-colonly",
        "barrier_001-colonly",
        "barrier_002-colonly",
    ]
    nodes = [t for n, t in read_nodes(built("paper-sketch", "industrial")[0]) if n == "barrier"]
    assert len(nodes) == len(lines)
    height = THEMES["industrial"].wall_height_m
    half = THEMES["industrial"].wall_thickness_m / 2
    for a, b in lines:
        a, b = np.array(a, float), np.array(b, float)
        mid = (a + b) / 2
        tris = min(
            nodes, key=lambda t: np.linalg.norm(t[:, :, [0, 2]].reshape(-1, 2).mean(0) - mid)
        )
        xz = tris[:, :, [0, 2]].reshape(-1, 2)  # layout (x, y)
        assert np.allclose(xz.mean(axis=0), mid, atol=0.05)
        assert tris[:, :, 1].max() == pytest.approx(height, abs=TOLERANCE_M)
        # its two ends lie on the line's two ends, and it is as thick as a wall
        u = (b - a) / np.linalg.norm(b - a)
        t = (xz - a) @ u
        across = np.abs((xz - a) @ np.array([-u[1], u[0]]))
        assert t.min() == pytest.approx(0, abs=TOLERANCE_M)
        assert t.max() == pytest.approx(np.linalg.norm(b - a), abs=TOLERANCE_M)
        assert across.max() == pytest.approx(half, abs=TOLERANCE_M)


def test_the_barriers_are_left_out_of_the_preview_render(built, tmp_path):
    layout = load_layout("paper-sketch")
    spec = scene_spec(layout, "industrial")
    bare = spec.model_copy(
        update={"primitives": [p for p in spec.primitives if p.name != "barrier"]}
    )
    assert len(bare.primitives) == len(spec.primitives) - 3  # the gap's and the edge's two
    build_in_blender(bare, None, tmp_path / "bare.png")
    with_barrier = np.asarray(Image.open(built("paper-sketch", "industrial")[1]).convert("RGB"))
    without = np.asarray(Image.open(tmp_path / "bare.png").convert("RGB"))
    assert np.array_equal(with_barrier, without)  # nothing visible is added at the gap or edge


def test_the_recorded_dressing_has_solid_prop_bodies_in_the_glb(blender, tmp_path):
    props = dress_sample("digital", replay_settings(data_dir=tmp_path)).props
    out = tmp_path / "dressed.glb"
    build_in_blender(scene_spec(load_layout("digital-sketch"), "desert", props=props), out)
    names = [n["name"] for n in read_gltf(out)[0]["nodes"] if "mesh" in n]
    assert len(set(names)) == len(names)
    kinds = {base_name(n) for n in names}
    assert {"crate", "barrel", "lamp_pole"} <= kinds  # the recorded dressing has all three
    solid = LAYOUT_SOLID | PROP_SOLID
    assert {n for n in names if n.endswith("-col")} == {n for n in names if base_name(n) in solid}


EVERY_PROP = [
    ("crate", {"size": 1.0}, ("plain", "banded", "stacked")),
    ("barrel", {"radius": 0.3, "height": 0.9}, ("plain", "banded", "pair")),
    ("sandbag_stack", {"length": 2.0, "layers": 2}, ("straight", "curved")),
    ("lamp", {"height": 3.0}, ("post", "arm")),
    ("rock", {"radius": 0.8}, ("boulder", "slab", "cluster")),
]


def test_every_prop_body_ends_in_col_and_its_decoration_does_not(blender, tmp_path):
    props = [
        {
            "name": name,
            "params": {
                "x": 5.0 + 4 * i,
                "y": 5.0 + 4 * j,
                "rotation_deg": 30.0,
                **size,
                "variant": v,
            },
        }
        for i, (name, size, variants) in enumerate(EVERY_PROP)
        for j, v in enumerate(variants)
    ]
    layout = Layout.model_validate({**CONCAVE_COVERS, "walls": [], "covers": []})
    out = tmp_path / "props.glb"
    build_in_blender(scene_spec(layout, "industrial", props=props), out)
    names = [n["name"] for n in read_gltf(out)[0]["nodes"] if "mesh" in n]
    by_kind = {base_name(n) for n in names}
    assert PROP_SOLID | PROP_LOOK_ONLY <= by_kind
    for name in names:
        assert name.endswith("-col") == (base_name(name) in LAYOUT_SOLID | PROP_SOLID), name
