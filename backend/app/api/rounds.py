"""GET /runs/{id}/rounds and /rounds/{round}/frames: recorded rounds of the newest playtest."""

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.api.errors import ApiError
from app.api.results import Point, _produced
from app.bots import watch
from app.layout import Layout

router = APIRouter()

Side = Literal["spawn_a", "spawn_b"]
Ending = Literal["elimination", "capture", "timeout"]


class RoundPickOut(BaseModel):
    id: str  # pass to the frames call
    winner: Side | None  # the spawn marker the winning team started at; null for a draw
    how: Ending
    seconds: float
    kills: int


class RoundsOut(BaseModel):
    layout_version: int  # the layout version that was played
    rounds: list[RoundPickOut]  # one of each winning side first; fewer if a side won none


class BotOut(BaseModel):
    side: Side  # the spawn marker the bot started at
    role: str
    died: int | None  # the first frame it is dead in


class ShotOut(BaseModel):
    frame: int
    shooter: int  # index into `bots`
    target: int
    hit: bool


class KillOut(BaseModel):
    frame: int
    bot: int  # the bot that died
    pos: Point  # metres
    by: int | None  # index into `bots` of the shooter whose hit killed it


class FramesOut(BaseModel):
    id: str
    layout_version: int
    winner: Side | None
    how: Ending
    seconds: float  # the round's length
    plans: dict[Side, str]  # how each side played: default, rush or split
    times: list[float]  # seconds at each frame
    bots: list[BotOut]
    frames: list[list[Point]]  # frames[k][i]: where bot i is, metres, layout contract
    shots: list[ShotOut]  # shots fired in a frame, one per shooter and target
    kills: list[KillOut]


async def _played(request: Request, run_id: str) -> tuple[Layout, int, int, int]:
    """The newest playtest's layout, its first batch's seed and rounds, and the layout version."""
    play = await _produced(request, run_id, "playtest", "playtest numbers")
    versions = (await request.app.state.runner.state(run_id)).get("layout_versions", [])
    found = next((v for v in versions if v["version"] == play["layout_version"]), None)
    batch = play["batches"][0] if play.get("batches") else None
    if found is None or batch is None:
        raise ApiError(404, "not_ready", "the playtest of this run has no rounds to watch")
    layout = Layout.model_validate(found["layout"])
    return layout, batch["seed"], batch["rounds"], play["layout_version"]


@router.get("/runs/{run_id}/rounds", response_model=RoundsOut)
async def get_rounds(run_id: str, request: Request) -> dict[str, Any]:
    """A few rounds of the newest playtest, a win for each side among them, to watch."""
    layout, seed, rounds, version = await _played(request, run_id)
    picks = await request.app.state.checks.run(watch.pick_rounds, layout, seed, rounds)
    return {"layout_version": version, "rounds": [vars(p) for p in picks]}


@router.get("/runs/{run_id}/rounds/{round_id}/frames", response_model=FramesOut)
async def get_round_frames(run_id: str, round_id: str, request: Request) -> dict[str, Any]:
    """One round played again from its seed (the one the playtest counted), frame by frame."""
    layout, seed, rounds, version = await _played(request, run_id)
    played = await request.app.state.checks.run(watch.replay, layout, seed, rounds, round_id)
    if played is None:
        raise ApiError(404, "not_found", "this playtest has no such round")
    return {
        **vars(played),
        "layout_version": version,
        "bots": [vars(b) for b in played.bots],
        "shots": [
            {"frame": f, "shooter": s, "target": t, "hit": hit} for f, s, t, hit in played.shots
        ],
        "kills": [{"frame": f, "bot": b, "pos": pos, "by": by} for f, b, pos, by in played.kills],
    }
