"""Large closed-in areas: solid block or room? Jev gives a lean, the user always decides."""

import io
from dataclasses import dataclass, replace
from typing import Literal

import cv2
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
from app.prompts import load_prompt, prompt_options, prompt_sections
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
    outline: tuple[tuple[float, float], ...] = ()  # the area's polygon in metres, to show it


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

    def outline_m2(self, cover: Cover, region: np.ndarray) -> float:
        """The floor inside a closed outline once its edges are walls, as rule 10 would count it."""
        edges = [Wall(a=cover.points[i - 1], b=p) for i, p in enumerate(cover.points)]
        grid = RuleContext(self.layout.model_copy(update={"walls": edges, "covers": []})).grid
        return round(int((region & ~grid.blocked).sum()) * CELL_M**2, 1)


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
        if (size := floor.outline_m2(cover, region)) >= min_area:
            areas.append(EnclosedArea("cover", size, _inside_point(grid, region), region, i))
    return areas


def _inside(points, p: tuple[float, float]) -> bool:
    return bool(point_in_polygon(np.array(p[0]), np.array(p[1]), points))


def find_enclosed_areas(
    reading: Reading, markers: Markers, config: Config | None = None
) -> list[EnclosedArea]:
    """Large areas nobody can reach from the spawns, biggest first. Code only, no model.

    Needs the markers: without them the whole walled-in play area would look like a sealed block.
    Skips an area that holds the objective, and an area all of whose floor lies in areas asked.
    """
    config = config if config is not None else load_config()
    floor = _Floor(reading.to_layout(markers), config)
    objective = floor.ctx.grid.cell_of(markers.objective)
    areas = [a for a in _walled_in(floor) + _closed_outlines(floor) if not a.region[objective]]
    areas.sort(key=lambda a: -a.area_m2)
    return _not_nested(areas, floor.walls_only.grid.blocked)


def _not_nested(areas: list[EnclosedArea], walls: np.ndarray) -> list[EnclosedArea]:
    """Drops an area whose floor (cells off the walls) all lies in areas kept, most floor first.

    Floor size, not area_m2, sets the order: a container has at least the floor it contains,
    while area_m2 leaves out the covers in a room.
    """
    asked = np.zeros_like(walls)
    kept = set()
    for area in sorted(areas, key=lambda a: -int((a.region & ~walls).sum())):
        own = area.region & ~walls
        if not own.any() or (own & ~asked).any():
            kept.add(area)
            asked |= area.region
    return [a for a in areas if a in kept]


def area_outline(layout: Layout, area: EnclosedArea) -> tuple[tuple[float, float], ...]:
    """The area's polygon in metres: a closed outline's points, else the region's cells traced."""
    if area.cover is not None:
        return tuple((float(x), float(y)) for x, y in layout.covers[area.cover].points)
    mask = area.region.astype(np.uint8)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    biggest = max(contours, key=cv2.contourArea)
    points = cv2.approxPolyDP(biggest, 1.0, closed=True)[:, 0, :]
    if len(points) < 3:
        points = biggest[:, 0, :]
    return tuple(
        (round((int(c) + 0.5) * CELL_M, 2), round((int(r) + 0.5) * CELL_M, 2)) for c, r in points
    )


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


def ask_block_or_room(
    reading: Reading,
    markers: Markers,
    client: DecisionClient,
    config: Config | None = None,
) -> list[ShapeQuestion]:
    """One question for the user per large area nobody can reach, biggest first.

    Jev is asked once for all areas; its answer only becomes the suggestion, so a refused or
    failed call still gives the question.
    """
    areas = find_enclosed_areas(reading, markers, config)
    if not areas:
        return []
    layout = reading.to_layout(markers)
    prompt = load_prompt("shapes_block_or_room")
    names = [f"area_{i:02d}" for i in range(len(areas))]
    texts = [
        prompt_sections(prompt.render(name=n, area=f"{a.area_m2:.0f}", x=a.point[0], y=a.point[1]))
        for n, a in zip(names, areas, strict=True)
    ]
    state: list[str | Picture] = [texts[0]["intro"]]
    questions = {}
    for name, area, text in zip(names, areas, texts, strict=True):
        state += [text["label"], render_area(layout, area)]
        questions[name] = Choice(
            instructions=text["question"], options=prompt_options(text["options"])
        )
    try:
        answers = client.decide(state, questions)
    except (JevError, BudgetExceeded, UnknownPrice) as error:  # the user is asked all the same
        gone = AskUser(f"Jev could not be asked ({type(error).__name__}).")
        answers = {name: gone for name in names}
    return [
        _question(area, text["ask"], answers[name], area_outline(layout, area))
        for name, area, text in zip(names, areas, texts, strict=True)
    ]


def _question(area: EnclosedArea, text: str, answer, outline) -> ShapeQuestion:
    base = ShapeQuestion(
        area.kind, area.area_m2, area.point, text, cover=area.cover, outline=outline
    )
    if isinstance(answer, AskUser):
        return replace(base, reason=answer.reason)
    assert isinstance(answer, ChoiceAnswer)  # a Choice question gets a ChoiceAnswer or AskUser
    return replace(
        base,
        suggestion=answer.choice,
        confidence=answer.confidence,
        probabilities=dict(answer.probabilities),
    )
