"""GET /runs/{id}/check, /playtest, /scene, the scene files, sketch.png and left-out."""

import json
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.agent.left_out import LEFT_OUT_FILE
from app.agent.read_stage import SKETCH_IMAGE
from app.agent.scene_stage import glb_name, preview_name
from app.api.errors import ApiError
from app.scene.themes import THEMES, sky_hex

router = APIRouter()

Point = tuple[float, float]


class RuleOut(BaseModel):
    id: int
    name: str
    kind: Literal["must", "suggest"]
    passed: bool
    value: float | None
    threshold: float | None
    unit: str
    explanation: str
    location: list[Point]  # metres, for markers on the map


class LayoutCheckOut(BaseModel):
    passed: bool  # every "must" rule holds
    rules: list[RuleOut]
    # lines in metres where the scene stands its invisible wall; the 3D view draws them as fences
    barriers: list[tuple[Point, Point]] = []


class CheckOut(LayoutCheckOut):
    layout_version: int  # the layout version that was checked (`versions[].version` of the run)


class SideOut(BaseModel):
    spawn: Literal["spawn_a", "spawn_b"]  # where team A started
    rounds: int
    a_wins: int
    b_wins: int
    draws: int
    a_win_rate: float | None
    a_win_ci95: tuple[float, float] | None
    borderline: bool = False  # the likely range holds 45% or 55% (plays of 4000 rounds per side)
    kills: int
    kills_near_x: float | None
    first_contact_s: float | None
    first_contact_rounds: int
    round_s: float
    endings: dict[str, int]


class KillZonesOut(BaseModel):
    cell_m: float
    cols: int
    rows: int
    counts: list[list[int]]  # counts[row][col], origin top-left


class BatchOut(BaseModel):
    seed: int
    rounds: int


class PlaytestOut(BaseModel):
    layout_version: int  # the layout version that was played
    rounds: int  # per arrangement
    normal: SideOut
    swapped: SideOut
    spawn_a_win_rate: float | None
    spawn_a_win_ci95: tuple[float, float] | None
    spawn_a_likely: tuple[float, float] | None = None  # over the versions, X and spawns nudged
    versions: list[list[int]] | None = None  # per version: the spawn_a side's wins, decided
    kills_near_x: float | None
    first_contact_s: float | None
    round_s: float
    kill_zones: KillZonesOut
    near_x_m: float
    capped: bool = False  # stopped at the bots' tick budget (fix-round options only)
    batches: list[BatchOut]
    fair: bool
    borderline: bool = False  # another playtest could say the opposite of `fair`


class SceneThemeOut(BaseModel):
    name: str
    glb: str  # path of the 3D file on this API
    preview: str  # path of the preview image
    sky: str  # the theme's sky colour as sRGB hex, for the viewer's background


class SceneDressingOut(BaseModel):
    props: int  # how many props stand in the scene
    note: str | None  # why there are none, when dressing was on and placed none


class SceneOut(BaseModel):
    layout_version: int | None  # the layout version it was built from; None: not known
    theme: str  # the theme to show first
    themes: list[SceneThemeOut]  # every theme the scene was built in, `theme` first
    note: str | None  # what still fails, when the scene was built from a map that misses the goal
    dressing: SceneDressingOut | None  # None: the scene was built without dressing


async def _produced(request: Request, run_id: str, key: str, what: str) -> dict[str, Any]:
    """The stage's result from the run's state; 404 `not_ready` before the stage made it."""
    result = (await request.app.state.runner.state(run_id)).get(key)
    if not result:
        raise ApiError(404, "not_ready", f"the {what} of this run is not there yet")
    return result


@router.get("/runs/{run_id}/check", response_model=CheckOut)
async def get_check(run_id: str, request: Request) -> dict[str, Any]:
    """The rule results of the layout version that was checked last (`layout_version`)."""
    return await _produced(request, run_id, "check", "rule results")


@router.get("/runs/{run_id}/playtest", response_model=PlaytestOut)
async def get_playtest(run_id: str, request: Request) -> dict[str, Any]:
    """The bot numbers of the layout version that was played last (`layout_version`)."""
    return await _produced(request, run_id, "playtest", "playtest numbers")


@router.get("/runs/{run_id}/scene", response_model=SceneOut)
async def get_scene(run_id: str, request: Request) -> SceneOut:
    """The built scene: the theme to show first and the files of every theme."""
    built = await _produced(request, run_id, "scene", "scene")
    version = built.get("layout_version")
    if version is None:  # built before scenes kept it: from the newest, unless edited since
        versions = (await request.app.state.runner.state(run_id))["layout_versions"]
        if not any(v["stage"] == "edit" for v in versions):
            version = versions[-1]["version"]
    base = f"/runs/{run_id}/scene"
    return SceneOut(
        layout_version=version,
        theme=built["theme"],
        note=built.get("note"),
        dressing=built.get("dressing"),
        themes=[
            SceneThemeOut(
                name=t["name"],
                glb=f"{base}/{t['name']}.glb",
                preview=f"{base}/{t['name']}.png",
                sky=sky_hex(THEMES[t["name"]].sky),
            )
            for t in built["themes"]
        ],
    )


async def _scene_file(
    request: Request, run_id: str, theme: str, name_of: Callable[[str], str], media_type: str
) -> FileResponse:
    """Serves a file named from a known theme in the recorded scene's folder, never a request
    path. A scene built before scenes had a folder each is in the run's own folder."""
    built = await _produced(request, run_id, "scene", "scene")  # also checks the run exists
    if theme not in THEMES:
        raise ApiError(404, "not_found", "there is no scene in that theme")
    folder = request.app.state.settings.run_files_dir / run_id / built.get("folder", "")
    path = folder / name_of(theme)
    if not path.is_file():
        raise ApiError(404, "not_ready", "the scene file of this run is not there")
    return FileResponse(path, media_type=media_type)


@router.get("/runs/{run_id}/scene/{theme}.glb", response_class=FileResponse)
async def get_scene_glb(run_id: str, theme: str, request: Request) -> FileResponse:
    return await _scene_file(request, run_id, theme, glb_name, "model/gltf-binary")


@router.get("/runs/{run_id}/scene/{theme}.png", response_class=FileResponse)
async def get_scene_preview(run_id: str, theme: str, request: Request) -> FileResponse:
    return await _scene_file(request, run_id, theme, preview_name, "image/png")


@router.get("/runs/{run_id}/sketch.png", response_class=FileResponse)
async def get_sketch(run_id: str, request: Request) -> FileResponse:
    """The image the reader read, as wide as the map (the layout's frame)."""
    state = await request.app.state.runner.state(run_id)  # also checks the run exists
    path = request.app.state.settings.run_files_dir / run_id / SKETCH_IMAGE
    if not path.is_file():
        if state.get("layout_versions"):  # read over: no picture will come
            raise ApiError(404, "not_found", "this run did not start from a sketch picture")
        raise ApiError(404, "not_ready", "the picture of this run is not there yet")
    return FileResponse(path, media_type="image/png")


class LeftOutOut(BaseModel):
    kind: Literal["specks", "note"]  # more kinds may come
    box: tuple[float, float, float, float]  # x, y, width, height in metres, y down


class LeftOutList(BaseModel):
    left_out: list[LeftOutOut]


@router.get("/runs/{run_id}/left-out", response_model=LeftOutList)
async def get_left_out(run_id: str, request: Request) -> dict[str, Any]:
    """The ink the reader left out of the map; empty when there is none or no sketch was read."""
    await request.app.state.runner.state(run_id)  # also checks the run exists
    path = request.app.state.settings.run_files_dir / run_id / LEFT_OUT_FILE
    if not path.is_file():
        return {"left_out": []}
    return {"left_out": json.loads(path.read_text())}
