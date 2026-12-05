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
from scripts import make_eval_sketches as gen
from scripts.eval_sketch_layouts import (
    all_layouts,
    cover_clearance,
    letter_clearance,
    narrowest_opening,
)

SPECS = {s.id: s for s in gen.specs()}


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
        # a pen skip (at most 0.55 m) stays a small part of the narrowest real opening
        assert narrowest_opening(lay) >= 2.0 and gen.GAP_VISIBLE_M[1] <= 0.3 * 2.0, name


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
