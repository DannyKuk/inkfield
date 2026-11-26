"""Large closed-in areas: solid block or room? Jev gives a lean, the user always decides.

An area is large when its walkable floor reaches rule 10's threshold, for both kinds. Two kinds:
a region walled in by walls that neither spawn can reach, and a closed outline the reader took
for a cover but that is as big as a room. Small closed shapes stay covers and are never asked
about. The reading is not changed: until the user answers, the area stays as drawn.
"""

import io
import re
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
from PIL import Image, ImageDraw

from app.layout import Cover, Layout, Markers, Wall
from app.llm.cost import BudgetExceeded, UnknownPrice
from app.llm.decision import (
    IMAGE_SIZE,
    AskUser,
    Choice,
    ChoiceAnswer,
    DecisionClient,
    JevError,
    Picture,
)
from app.prompts import load_prompt
from app.reader.sketch import Reading
from app.rules.base import RuleContext, run_rule
from app.rules.config import Config, load_config
from app.rules.grid import CELL_M, WALL_THICKNESS_M, point_in_polygon
from app.rules.paths import components

CROP_MARGIN = 0.5  # the picture shows this much of the area's longest side around it
TINT = (255, 150, 150)
LOW_GREY = (170, 170, 170)

Kind = Literal["walls", "cover"]


@dataclass(frozen=True, eq=False)
class EnclosedArea:
    """A large area nobody can walk into. `cover` is the reading's cover for a closed outline."""

    kind: Kind
    area_m2: float
    point: tuple[float, float]  # a point inside it, in metres
    region: np.ndarray  # walk-grid cells (rows, cols) it covers
    cover: int | None = None


@dataclass(frozen=True)
class ShapeQuestion:
    """The question for the user. `suggestion` is Jev's lean, only a default to show."""

    kind: Kind
    area_m2: float
    point: tuple[float, float]
    text: str
    options: tuple[str, ...] = ("block", "room")
    cover: int | None = None
    suggestion: str | None = None  # "block" or "room"; None when Jev gave no usable answer
    confidence: float = 0.0
    probabilities: dict[str, float] | None = None
    reason: str = ""  # why there is no suggestion


def _inside_point(grid, region: np.ndarray) -> tuple[float, float]:
    """The centre of the region's cell nearest its average, so the point lies in the region."""
    centres = grid.centres[region]
    best = int(np.argmin(np.hypot(*(centres - centres.mean(axis=0)).T)))
    return round(float(centres[best][0]), 1), round(float(centres[best][1]), 1)


def _polygon_area(points) -> float:
    xs, ys = np.array(points).T
    return float(abs(np.dot(xs, np.roll(ys, -1)) - np.dot(ys, np.roll(xs, -1))) / 2)


class _Floor:
    """Walk grids of one layout, and the floor of what spawns reach."""

    def __init__(self, layout: Layout, config: Config) -> None:
        self.layout, self.config = layout, config
        self.ctx = RuleContext(layout, config)
        self.walls_only = RuleContext(layout.model_copy(update={"covers": []}), config)
        self.grid = self.walls_only.map_grid
        self.labels, _ = components(self.grid)

    def m2(self, region: np.ndarray) -> float:
        """Walkable floor of a region, as rule 10 counts it: covers are not floor."""
        return round(int((region & ~self.ctx.grid.blocked).sum()) * CELL_M**2, 1)

    def reached_m2(self) -> float:
        """The floor of the areas the spawns stand in."""
        spawns = [self.layout.markers.spawn_a, self.layout.markers.spawn_b]
        cells = [self.grid.nearest_walkable(p) for p in spawns]
        reached = {int(self.labels[c]) for c in cells if c is not None}
        return sum(self.m2(self.labels == label) for label in reached)

    def outline_m2(self, cover: Cover, point: tuple[float, float]) -> float:
        """The floor inside a closed outline once its edges are walls, as rule 10 would count it."""
        edges = [Wall(a=cover.points[i - 1], b=p) for i, p in enumerate(cover.points)]
        grid = RuleContext(self.layout.model_copy(update={"walls": edges, "covers": []})).grid
        labels, _ = components(grid)
        label = labels[grid.cell_of(point)]
        return round(int((labels == label).sum()) * CELL_M**2, 1) if label >= 0 else 0.0


def _walled_in(floor: _Floor) -> list[EnclosedArea]:
    """The areas rule 10 flags: walled in, large, out of reach of both spawns."""
    result = run_rule(10, floor.layout, floor.config)
    if result.value is None:  # both spawns are buried: no area can be called reachable
        return []
    areas = []
    for point in result.location:
        region = floor.labels == floor.labels[floor.grid.cell_of(point)]
        areas.append(EnclosedArea("walls", floor.m2(region), point, region))
    return areas


def _closed_outlines(floor: _Floor) -> list[EnclosedArea]:
    """Closed shapes as big as a room, with no spawn inside, that the reader took for covers."""
    layout = floor.layout
    min_area = floor.config["sealed_areas"]["min_area_m2"]
    grid = floor.ctx.grid
    spawns = [layout.markers.spawn_a, layout.markers.spawn_b]
    areas = []
    for i, cover in enumerate(layout.covers):
        if _polygon_area(cover.points) < min_area or any(_inside(cover.points, p) for p in spawns):
            continue
        region = point_in_polygon(grid.centres[..., 0], grid.centres[..., 1], cover.points)
        if not region.any():
            continue
        point = _inside_point(grid, region)
        if (size := floor.outline_m2(cover, point)) >= min_area:
            areas.append(EnclosedArea("cover", size, point, region, i))
    return areas


def _inside(points, p: tuple[float, float]) -> bool:
    return bool(point_in_polygon(np.array(p[0]), np.array(p[1]), points))


def find_enclosed_areas(
    reading: Reading, markers: Markers, config: Config | None = None
) -> list[EnclosedArea]:
    """Large areas nobody can reach from the spawns, biggest first. Code only, no model.

    Needs the markers: "nobody can reach" means from the spawns, and without them the whole
    walled-in play area would look like a sealed block. Both kinds are measured as rule 10 does
    (walkable floor inside the walls, against its threshold). Not asked about: an area that holds
    the objective or is bigger than all the spawns reach (a wrong marker, which the marker checks
    and rule 10 flag), and an area inside another one that is asked about.
    """
    config = config if config is not None else load_config()
    floor = _Floor(reading.to_layout(markers), config)
    reached = floor.reached_m2()
    objective = floor.ctx.grid.cell_of(markers.objective)
    areas = [
        a
        for a in _walled_in(floor) + _closed_outlines(floor)
        if a.area_m2 <= reached and not a.region[objective]
    ]
    areas.sort(key=lambda a: -a.area_m2)
    kept: list[EnclosedArea] = []
    for area in areas:
        cell = floor.ctx.grid.cell_of(area.point)
        if not any(outer.region[cell] for outer in kept):
            kept.append(area)
    return kept


def render_area(layout: Layout, area: EnclosedArea) -> Picture:
    """A top-down picture around the area: walls black, covers grey, the area tinted red."""
    rows, cols = np.nonzero(area.region)
    x0, x1 = cols.min() * CELL_M, (cols.max() + 1) * CELL_M
    y0, y1 = rows.min() * CELL_M, (rows.max() + 1) * CELL_M
    side = max(x1 - x0, y1 - y0) * (1 + 2 * CROP_MARGIN)
    left, top = (x0 + x1) / 2 - side / 2, (y0 + y1) / 2 - side / 2
    scale = IMAGE_SIZE / side

    def px(p) -> tuple[float, float]:
        return (p[0] - left) * scale, (p[1] - top) * scale

    centres = (np.arange(IMAGE_SIZE) + 0.5) / scale
    col = np.floor((left + centres) / CELL_M).astype(int)
    row = np.floor((top + centres) / CELL_M).astype(int)
    n_rows, n_cols = area.region.shape
    on_map = ((row >= 0) & (row < n_rows))[:, None] & ((col >= 0) & (col < n_cols))[None, :]
    tinted = area.region[np.ix_(np.clip(row, 0, n_rows - 1), np.clip(col, 0, n_cols - 1))] & on_map
    pixels = np.full((IMAGE_SIZE, IMAGE_SIZE, 3), 255, np.uint8)
    pixels[tinted] = TINT
    image = Image.fromarray(pixels)
    draw = ImageDraw.Draw(image)
    line = max(1, round(WALL_THICKNESS_M * scale))
    for i, cover in enumerate(layout.covers):
        points = [px(p) for p in cover.points]
        if i == area.cover:  # its inside is the tinted area: outline only
            draw.polygon(points, outline=(0, 0, 0), width=line)
        else:
            draw.polygon(points, fill=LOW_GREY, outline=(0, 0, 0))
    for wall in layout.walls:
        draw.line([px(wall.a), px(wall.b)], fill=(0, 0, 0), width=line)
    out = io.BytesIO()
    image.save(out, "PNG")
    return Picture(out.getvalue())


def _sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (\w+)\n", text, flags=re.MULTILINE)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2], strict=True)}


def _options(text: str) -> dict[str, str]:
    return dict(line[2:].split(": ", 1) for line in text.splitlines() if line.startswith("- "))


def ask_block_or_room(
    reading: Reading,
    markers: Markers,
    client: DecisionClient,
    config: Config | None = None,
) -> list[ShapeQuestion]:
    """One question for the user per large area nobody can reach, biggest first.

    Jev is asked once for all areas (no call when there are none); its answer only becomes the
    suggestion. A refused or failed call, or one the budget or price list stops, still gives the
    question, without a suggestion.
    """
    areas = find_enclosed_areas(reading, markers, config)
    if not areas:
        return []
    layout = reading.to_layout(markers)
    prompt = load_prompt("shapes_block_or_room")
    names = [f"area_{i:02d}" for i in range(len(areas))]
    texts = [
        _sections(prompt.render(name=n, area=f"{a.area_m2:.0f}", x=a.point[0], y=a.point[1]))
        for n, a in zip(names, areas, strict=True)
    ]
    state: list[str | Picture] = [texts[0]["intro"]]
    questions = {}
    for name, area, text in zip(names, areas, texts, strict=True):
        state += [text["label"], render_area(layout, area)]
        questions[name] = Choice(instructions=text["question"], options=_options(text["options"]))
    try:
        answers = client.decide(state, questions)
    except (JevError, BudgetExceeded, UnknownPrice) as error:  # the user is asked all the same
        gone = AskUser(f"Jev could not be asked ({type(error).__name__}).")
        answers = {name: gone for name in names}
    return [
        _question(area, text["ask"], answers[name])
        for name, area, text in zip(names, areas, texts, strict=True)
    ]


def _question(area: EnclosedArea, text: str, answer) -> ShapeQuestion:
    base = ShapeQuestion(area.kind, area.area_m2, area.point, text, cover=area.cover)
    if isinstance(answer, AskUser):
        return replace(base, reason=answer.reason)
    assert isinstance(answer, ChoiceAnswer)  # a Choice question gets a ChoiceAnswer or AskUser
    return replace(
        base,
        suggestion=answer.choice,
        confidence=answer.confidence,
        probabilities=dict(answer.probabilities),
    )
