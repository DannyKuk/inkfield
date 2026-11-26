"""A synthetic sketch with large closed-in areas, and Jev's recorded answers for it.

Run `MODEL_MODE=record uv run python -m tests.jev_shapes` once; it prints the calls and their cost.
"""

import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from app.layout import Markers
from app.reader import read_sketch

PX_PER_M = 10  # the sketch is 800 x 450 px: 80 x 45 m at the reader's default width
SKETCH_PX = (800, 450)
LINE_PX = 4
MARKERS = Markers(spawn_a=(8.0, 42.0), spawn_b=(72.0, 40.0), objective=(50.0, 25.0))


def _box(
    draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, door=None, overshoot=True
) -> None:
    """A rectangle of straight lines; `door` is (x_from, x_to) left open in the bottom side.

    The top side runs 3 m past the left corner, as a hand would: a pure loop of lines has no
    corner to start a trace from.
    """
    lines = [((x0 - 30 * overshoot, y0), (x1, y0)), ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))]
    lines += (
        [((x0, y1), (door[0], y1)), ((door[1], y1), (x1, y1))] if door else [((x0, y1), (x1, y1))]
    )
    for a, b in lines:
        draw.line([a, b], fill=0, width=LINE_PX)


def synthetic_sketch(door: bool = False, overshoot: bool = True) -> np.ndarray:
    """Four boxes on a white page; with `door` the big walled-in one gets a doorway.

    Top left: 24 x 12 m, four walls. Top middle: 16 x 10 m closed outline (read as a cover).
    Top right: 4 x 4 m closed shape (a small cover). Bottom left: 24 x 12 m with a 2.5 m doorway.
    """
    image = Image.new("L", SKETCH_PX, 255)
    draw = ImageDraw.Draw(image)
    _box(draw, 40, 40, 280, 160, door=(140, 165) if door else None, overshoot=overshoot)
    _box(draw, 400, 40, 560, 140)
    _box(draw, 620, 60, 660, 100)
    _box(draw, 40, 250, 280, 370, door=(140, 165))
    return np.asarray(image.convert("RGB"))


def record() -> None:
    from app.llm.cost import CallStore, RunLedger
    from app.llm.decision import DecisionClient
    from app.reader.shapes import ask_block_or_room
    from tests.replay import require_record_mode

    settings = require_record_mode()

    with tempfile.TemporaryDirectory() as tmp:
        store = CallStore(Path(tmp) / "calls.sqlite")
        client = DecisionClient(settings, ledger=RunLedger(store, "record", 0.05))
        for q in ask_block_or_room(read_sketch(synthetic_sketch()), MARKERS, client):
            print(q.kind, q.area_m2, q.point, q.suggestion, q.confidence)
        calls = store.calls("record")
        print(len(calls), "calls, cost", sum(c.cost_usd or 0 for c in calls))


if __name__ == "__main__":
    record()
