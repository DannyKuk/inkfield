"""GET /runs/{id}/check, /playtest, /scene and the scene files; 404 until a stage made them."""

from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.agent.scene_stage import GLB, PREVIEW
from app.api.errors import ApiError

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


class CheckOut(BaseModel):
    layout_version: int  # the layout version that was checked (`versions[].version` of the run)
    passed: bool  # every "must" rule holds
    rules: list[RuleOut]


class SideOut(BaseModel):
    spawn: Literal["spawn_a", "spawn_b"]  # where team A started
    rounds: int
    a_wins: int
    b_wins: int
    draws: int
    a_win_rate: float | None
    a_win_ci95: tuple[float, float] | None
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
    kills_near_x: float | None
    first_contact_s: float | None
    round_s: float
    kill_zones: KillZonesOut
    near_x_m: float
    batches: list[BatchOut]
    fair: bool


class SceneOut(BaseModel):
    theme: str
    glb: str  # path of the 3D file on this API
    preview: str  # path of the preview image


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
    """The built scene: its theme and where to fetch the files."""
    built = await _produced(request, run_id, "scene", "scene")
    return SceneOut(
        theme=built["theme"], glb=f"/runs/{run_id}/scene.glb", preview=f"/runs/{run_id}/scene.png"
    )


async def _scene_file(request: Request, run_id: str, name: str, media_type: str) -> FileResponse:
    """Serves one of the two known file names from the run's own folder, never a request path."""
    await _produced(request, run_id, "scene", "scene")  # also checks the run exists
    path = request.app.state.settings.run_files_dir / run_id / name
    if not path.is_file():
        raise ApiError(404, "not_ready", "the scene file of this run is not there")
    return FileResponse(path, media_type=media_type)


@router.get("/runs/{run_id}/scene.glb", response_class=FileResponse)
async def get_scene_glb(run_id: str, request: Request) -> FileResponse:
    return await _scene_file(request, run_id, GLB, "model/gltf-binary")


@router.get("/runs/{run_id}/scene.png", response_class=FileResponse)
async def get_scene_preview(run_id: str, request: Request) -> FileResponse:
    return await _scene_file(request, run_id, PREVIEW, "image/png")
