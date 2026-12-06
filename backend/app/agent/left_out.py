"""The ink the reader left out of the map, in metres, kept per run for the editor to show greyed."""

import json
import os
import tempfile
from collections.abc import Collection
from pathlib import Path
from typing import Any

import numpy as np

from app.reader.markers import specks

LEFT_OUT_FILE = "left_out.json"  # in the run's folder, next to the sketch picture
SPECKS = "specks"
NOTE = "note"

Box = tuple[int, int, int, int]  # x, y, w, h in px


def left_out(reading: Any, markers: Collection[int] = ()) -> list[dict[str, Any]]:
    """Pen specks and set-aside writing as `{"kind", "box": [x, y, w, h]}`, in metres, y down.

    `markers` are the cutouts read as A, B or X: a speck picked as one is on the map.
    """
    pixels = getattr(reading, "pixels", None)
    if pixels is None:
        return []
    width_px, height_px = pixels.size_px
    scale = reading.size_m[0] / width_px

    def metres(box: Box) -> list[float]:
        return [round(v * scale, 3) for v in box]

    dots = [i for i in specks(reading) if i not in markers]
    found = [{"kind": SPECKS, "box": metres(reading.cutouts[i].box_px)} for i in dots]
    for line in pixels.writing:
        if line.set_aside and (box := _within(line.box, pixels.writing_ink, width_px, height_px)):
            found.append({"kind": NOTE, "box": metres(box)})
    return found


def _within(band: Box, ink: np.ndarray | None, width: int, height: int) -> Box | None:
    """The line's band cut to the picture, and drawn in to the set-aside ink inside it."""
    x0, y0 = max(0, band[0]), max(0, band[1])
    x1, y1 = min(width, band[0] + band[2]), min(height, band[1] + band[3])
    if x1 <= x0 or y1 <= y0:
        return None
    if ink is not None:
        ys, xs = np.nonzero(ink[y0:y1, x0:x1])
        if len(xs):
            x1, y1 = x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1
            x0, y0 = x0 + int(xs.min()), y0 + int(ys.min())
    return x0, y0, x1 - x0, y1 - y0


def keep_left_out(reading: Any, path: Path, markers: Collection[int] = ()) -> None:
    """Writes the run's list; every read pass writes it again, as an answer sets more aside."""
    if getattr(reading, "pixels", None) is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as tmp:
            json.dump(left_out(reading, markers), tmp)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
