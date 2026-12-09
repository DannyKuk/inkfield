"""The eval sketch generator: layouts, same seed same bytes, clean PNGs, truth that lands on ink."""

import io
import json
import struct
from collections import Counter

import cv2
import numpy as np
import pytest
from PIL import Image

from app.layout import Layout
from app.llm.recording import pixel_digest
from scripts import make_eval_sketches as gen
from scripts.eval_sketch_layouts import (
    all_layouts,
    box_distance,
    cover_clearance,
    letter_clearance,
    narrowest_opening,
    wall_joints,
)

SPECS = {s.id: s for s in gen.specs()}
FIXTURES = gen.OUT
NEAR_M = 0.8  # the match rule's distance for a wall or a cover outline
SHARE = 0.9  # and the share of its length that must lie within it
BRIDGE_M = 1.0  # the reader closes a gap between collinear stroke ends under this


def truth_of(sid: str) -> dict:
    return json.loads((FIXTURES / f"{sid}.truth.json").read_text())


def ink_distance(sid: str) -> np.ndarray:
    """Pixels to the nearest ink, for the committed picture."""
    gray = cv2.cvtColor(cv2.imread(str(FIXTURES / f"{sid}.png")), cv2.COLOR_BGR2GRAY)
    gray = gray.astype(np.float32)
    ink = gray < cv2.dilate(gray, np.ones((31, 31), np.uint8)) - 40
    return cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, 5)


def one_per_medium(rotated: bool | None = None) -> list[str]:
    """The first sketch of each medium, with or without rotation (None: any)."""
    out = []
    for medium in gen.MEDIA:
        for s in SPECS.values():
            if s.medium == medium and (rotated is None or bool(s.pattern[2]) == rotated):
                out.append(s.id)
                break
    return out


def test_the_set_has_enough_sketches_layouts_and_every_distortion() -> None:
    layouts = all_layouts()
    assert len(SPECS) >= 30 and len(layouts) >= 6
    assert Counter(s.medium for s in SPECS.values()) == Counter(
        {m: len(layouts) for m in gen.MEDIA}
    )
    for medium in gen.MEDIA:
        mine = [s.pattern for s in SPECS.values() if s.medium == medium]
        for i in range(4):  # noise, gaps, rotation, light each appear on this medium
            assert sum(p[i] for p in mine) >= 3, (medium, i)
        assert (0, 0, 0, 0) in mine


def test_every_layout_is_valid_and_leaves_room_for_the_drawing() -> None:
    for name, lay in all_layouts().items():
        Layout.model_validate(lay)
        assert letter_clearance(lay) >= 1.0 and cover_clearance(lay) >= 1.0, name
        assert narrowest_opening(lay) >= 2.0, name


def test_the_same_seed_gives_the_same_files() -> None:
    for sid in one_per_medium():
        first, second = gen.make_one(SPECS[sid]), gen.make_one(SPECS[sid])
        assert first == second, sid


def test_pngs_carry_pixels_only() -> None:
    _, data, _ = gen.make_one(SPECS[one_per_medium()[2]])
    chunks, pos = [], 8
    while pos < len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        chunks.append(data[pos + 4 : pos + 8])
        pos += 12 + n
    assert set(chunks) == {b"IHDR", b"IDAT", b"IEND"}
    im = Image.open(io.BytesIO(data))
    assert im.size == (gen.W, gen.H) and not im.info


@pytest.mark.parametrize("sid", one_per_medium(rotated=True))
def test_the_image_frame_truth_lies_on_the_ink(sid: str) -> None:
    """Catches a wrong rotation centre, sign or warp order: the drawn walls sit where truth says."""
    img, truth = gen.render(SPECS[sid])
    assert truth["distortions"]["rotation"]["degrees"] != 0
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    background = cv2.dilate(gray, np.ones((31, 31), np.uint8))
    ink = cv2.erode(gray, np.ones((11, 11), np.uint8)) < background - 30  # ink within 5 px
    scale = gen.W / gen.FRAME_M
    hit = total = 0
    for w in truth["truth_image"]["walls"]:
        (ax, ay), (bx, by) = w["a"], w["b"]
        n = max(2, int(np.hypot(bx - ax, by - ay) * 2))
        for t in np.linspace(0.1, 0.9, n):
            x = (ax + (bx - ax) * t) * scale - 0.5
            y = (ay + (by - ay) * t) * scale - 0.5
            total += 1
            hit += bool(ink[round(y), round(x)])
    assert hit / total > 0.9, (sid, hit / total)
    for key, (mx, my) in truth["truth_image"]["markers"].items():  # a letter is inked there
        x, y = round(mx * scale - 0.5), round(my * scale - 0.5)
        assert ink[y - 30 : y + 30, x - 30 : x + 30].sum() > 40, (sid, key)
    Layout.model_validate(truth["truth_image"])
    json.dumps(truth)


def test_the_committed_files_are_what_the_generator_writes() -> None:
    lit = ["pillars-paper", "slabs-whiteboard"]  # photos with uneven light: the shade and lens path
    for sid in dict.fromkeys(one_per_medium() + one_per_medium(rotated=True) + lit):
        _, data, truth = gen.make_one(SPECS[sid])
        assert pixel_digest((FIXTURES / f"{sid}.png").read_bytes()) == pixel_digest(data), sid
        assert (FIXTURES / f"{sid}.truth.json").read_text() == truth, sid
    on_disk = {p.name[: -len(".truth.json")] for p in FIXTURES.glob("*.truth.json")}
    assert on_disk == set(SPECS) == {p.stem for p in FIXTURES.glob("*.png")}


@pytest.mark.parametrize("sid", SPECS)
def test_every_wall_and_cover_is_inked_within_the_match_distance(sid: str) -> None:
    """A reader that sees this picture truly can match the key: ink lies along every truth line."""
    dist, truth = ink_distance(sid), truth_of(sid)
    scale = gen.W / gen.FRAME_M

    def share(edges) -> float:
        hit = total = 0
        for (ax, ay), (bx, by) in edges:
            n = max(2, int(np.hypot(bx - ax, by - ay) * 4))
            for t in np.linspace(0, 1, n):
                x = round((ax + (bx - ax) * t) * scale - 0.5)
                y = round((ay + (by - ay) * t) * scale - 0.5)
                total += 1
                hit += bool(0 <= x < gen.W and 0 <= y < gen.H and dist[y, x] <= NEAR_M * scale)
        return hit / total

    image = truth["truth_image"]
    for w in image["walls"]:
        assert share([(w["a"], w["b"])]) >= SHARE, (sid, w)
    for c in image["covers"]:
        ring = c["points"] + [c["points"][0]]
        assert share(zip(ring, ring[1:], strict=False)) >= SHARE, (sid, c["points"][0])
    # and the pen itself stayed within its cap of the intended lines, in the image's metres
    assert truth["pen"]["max_offset_m"] * truth["scale"]["max"] <= 0.5, sid


@pytest.mark.parametrize("sid", SPECS)
def test_framing_stays_inside_what_the_keys_are_sized_for(sid: str) -> None:
    scale = truth_of(sid)["scale"]
    assert 0.75 <= scale["min"] <= scale["max"] <= 1.33, sid


@pytest.mark.parametrize("sid", SPECS)
def test_skips_keep_clear_of_corners_ends_joints_and_letters(sid: str) -> None:
    truth = truth_of(sid)
    lay = truth["truth_map"]
    skips = (truth["distortions"]["gaps"] or {"skips": []})["skips"]
    corners = np.array(
        wall_joints(lay) + [p for c in lay["covers"] for p in map(tuple, c["points"])]
    )
    for sk in skips:
        at = np.array(sk["at_m"])
        assert np.hypot(*(corners - at).T).min() >= gen.GAP_EDGE_M - 0.01, (sid, sk)
        for m in lay["markers"].values():
            assert box_distance(at, m) >= gen.GAP_EDGE_M - 0.01, (sid, sk)


@pytest.mark.parametrize("sid", SPECS)
def test_every_skip_stays_under_the_readers_bridge(sid: str) -> None:
    """A skip plus the pen's own width, in the image, is a gap the reader closes."""
    truth = truth_of(sid)
    gaps = truth["distortions"]["gaps"]
    width = gen.STYLES[truth["medium"]]["width_m"]
    for sk in gaps["skips"] if gaps else []:
        assert (sk["visible_m"] + width) * truth["scale"]["max"] < BRIDGE_M, (sid, sk)
