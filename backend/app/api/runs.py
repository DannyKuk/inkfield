"""The run routes: start, read, answer, save a layout, read a layout version, check."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import asdict, replace
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.formparsers import MultiPartException, MultiPartParser

from app.agent import check_stage
from app.agent.read_stage import MAX_LETTERS_ANSWER
from app.agent.runs import PipelineRunner, Run, RunStatus
from app.agent.trace import Outcome
from app.api import results, rounds
from app.api.drivers import RunDrivers
from app.api.errors import ApiError
from app.api.results import LayoutCheckOut
from app.layout import Layout
from app.uploads import MAX_UPLOAD_BYTES, store_upload

router = APIRouter()
router.include_router(results.router)
router.include_router(rounds.router)

MAX_JSON_BYTES = 1024 * 1024
# The letters answer is JSON inside JSON, so its quotes are escaped twice: 1.5x plus framing.
MAX_ANSWER_BYTES = MAX_LETTERS_ANSWER + MAX_LETTERS_ANSWER // 2 + 1024
MULTIPART_SLACK = 1024 * 1024  # form framing around the file


class CreateRunJson(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layout: Layout


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interrupt_id: str
    answer: str


class VersionOut(BaseModel):
    version: int
    stage: str
    note: str
    round: int | None = None  # made by `apply`: its fix round, approved option id, change cost
    option: str | None = None
    cost: float | None = None


class StageOut(BaseModel):
    stage: str
    round: int | None
    layout_version: int | None
    started: str
    seconds: float
    cost_usd: float
    outcome: Outcome


class RunOut(BaseModel):
    id: str
    created: str
    updated: str
    status: RunStatus
    stage: str | None
    cost_usd: float
    error: str | None
    question: dict[str, Any] | None  # while waiting: interrupt_id, round, question, options, skip
    layout: dict[str, Any] | None  # the newest layout version (metres, see the layout contract)
    versions: list[VersionOut]  # one per layout change; the first is what was read
    stages: list[StageOut]  # every stage run so far, oldest first, with its time and spend
    fix_rounds: Literal["stub", "luna"]  # "stub": the fix cards are a fixture, not checked
    model_mode: Literal["live", "record", "replay"]  # "replay": the model answers are recorded


def _runner(request: Request) -> PipelineRunner:
    return request.app.state.runner


def _drivers(request: Request) -> RunDrivers:
    return request.app.state.drivers


async def run_out(request: Request, run_id: str) -> RunOut:
    run: Run = await _runner(request).view(run_id)
    if _drivers(request).busy(run_id) and run.status is not RunStatus.RUNNING:
        run = replace(run, status=RunStatus.RUNNING, question=None)  # driver not started yet
    state = await _runner(request).state(run_id)
    versions = state.get("layout_versions", [])
    settings = request.app.state.settings
    fields = {k: getattr(run, k) for k in RunOut.model_fields if hasattr(run, k)}
    for mode in ("fix_rounds", "model_mode"):  # a run from before they were kept: today's setting
        fields[mode] = fields[mode] or getattr(settings, mode)
    return RunOut(
        **fields,
        layout=versions[-1]["layout"] if versions else None,
        versions=[VersionOut(**{k: v.get(k) for k in VersionOut.model_fields}) for v in versions],
        stages=[StageOut(**asdict(s)) for s in _runner(request).stages.list(run_id)],
    )


class _InMemoryParser(MultiPartParser):
    # The body is capped below, so a file part never outgrows memory: the original never hits disk.
    spool_max_size = MAX_UPLOAD_BYTES + MULTIPART_SLACK + 1


async def _capped_stream(request: Request, limit: int, message: str) -> AsyncIterator[bytes]:
    """The body in chunks; refused as soon as it passes `limit`, with or without Content-Length."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise ApiError(413, "too_large", message)
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise ApiError(413, "too_large", message)
        yield chunk


async def _layout_from_json(request: Request) -> dict[str, Any]:
    chunks = [
        c async for c in _capped_stream(request, MAX_JSON_BYTES, "the layout is larger than 1 MB")
    ]
    try:
        return CreateRunJson.model_validate_json(b"".join(chunks)).layout.model_dump(mode="json")
    except ValidationError as error:
        raise RequestValidationError(
            error.errors(include_url=False, include_context=False, include_input=False)
        ) from error


async def _store_image(request: Request) -> str:
    limit = MAX_UPLOAD_BYTES + MULTIPART_SLACK
    stream = _capped_stream(request, limit, "the upload is larger than 15 MB")
    parser = _InMemoryParser(request.headers, stream)
    try:
        form = await parser.parse()
    except MultiPartException as error:
        raise ApiError(400, "bad_form", error.message) from error
    try:
        image = form.get("image")
        if image is None or isinstance(image, str):
            raise ApiError(422, "missing_image", "send the picture as a file in the field 'image'")
        data = await image.read(MAX_UPLOAD_BYTES + 1)  # one byte over is enough to refuse it
    finally:
        await form.close()
    stored = await asyncio.to_thread(store_upload, data, request.app.state.settings)
    return str(stored.path)


@router.post("/runs", status_code=202, response_model=RunOut)
async def create_run(request: Request) -> RunOut:
    """Starts a run from a sketch image (multipart, field `image`) or a layout (JSON)."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind == "application/json":
        layout, upload = await _layout_from_json(request), None
    elif kind == "multipart/form-data":
        layout, upload = None, await _store_image(request)
    else:
        raise ApiError(
            415,
            "unsupported_media_type",
            "send multipart/form-data with an 'image' file, or application/json with a 'layout'",
        )
    run_id, graph_input = _runner(request).create(layout=layout, upload=upload)
    _drivers(request).start(run_id, graph_input)
    return await run_out(request, run_id)


@router.post("/check", response_model=LayoutCheckOut)
async def check_layout(request: Request) -> dict[str, Any]:
    """The rule results of a layout that is not a run; nothing is saved."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/json":
        raise ApiError(415, "unsupported_media_type", "send application/json with a 'layout'")
    layout = await _layout_from_json(request)
    return await request.app.state.checks.run(check_stage.check_layout, layout)


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: str, request: Request) -> RunOut:
    return await run_out(request, run_id)


@router.get("/runs/{run_id}/layout/{version}")
async def get_layout_version(run_id: str, version: int, request: Request) -> dict[str, Any]:
    """The layout of one map version of the run."""
    state = await _runner(request).state(run_id)
    for entry in state.get("layout_versions", []):
        if entry["version"] == version:
            return entry["layout"]
    raise ApiError(404, "not_found", "this run has no such map version")


async def _answer_body(request: Request) -> AnswerIn:
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/json":
        raise ApiError(415, "unsupported_media_type", "send application/json")
    message = f"the answer is larger than {MAX_ANSWER_BYTES} bytes"
    raw = b"".join([c async for c in _capped_stream(request, MAX_ANSWER_BYTES, message)])
    if not raw:
        raise RequestValidationError(
            [{"type": "missing", "loc": ("body",), "msg": "Field required"}]
        )
    try:
        data = json.loads(raw)
    except ValueError as error:  # includes bad UTF-8
        position = getattr(error, "pos", 0)
        raise RequestValidationError(
            [{"type": "json_invalid", "loc": ("body", position), "msg": "JSON decode error"}]
        ) from error
    try:
        return AnswerIn.model_validate(data, from_attributes=True)  # same error types as FastAPI
    except ValidationError as error:
        errors = error.errors(include_url=False, include_context=False, include_input=False)
        raise RequestValidationError([{**e, "loc": ("body", *e["loc"])} for e in errors]) from error


_ANSWER_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {"schema": AnswerIn.model_json_schema()}},
    }
}


@router.post(
    "/runs/{run_id}/answer", status_code=202, response_model=RunOut, openapi_extra=_ANSWER_BODY
)
async def answer_run(run_id: str, request: Request) -> RunOut:
    """Answers the question the run waits on; the run continues in the background."""
    body = await _answer_body(request)
    runner = _runner(request)
    command = runner.resume_input(await runner.view(run_id), body.interrupt_id, body.answer)
    _drivers(request).start(run_id, command)
    return await run_out(request, run_id)


class EditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layout: Layout
    base_version: int  # the version the editor opened: a newer one means the map changed since


async def _edit_body(request: Request) -> EditIn:
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/json":
        raise ApiError(415, "unsupported_media_type", "send application/json with a 'layout'")
    message = "the layout is larger than 1 MB"
    raw = b"".join([c async for c in _capped_stream(request, MAX_JSON_BYTES, message)])
    try:
        return EditIn.model_validate_json(raw)
    except ValidationError as error:
        raise RequestValidationError(
            error.errors(include_url=False, include_context=False, include_input=False)
        ) from error


@router.post("/runs/{run_id}/layout", status_code=202, response_model=RunOut)
async def save_layout(run_id: str, request: Request) -> RunOut:
    """Saves an edited layout as a new version and runs again from the rule checks."""
    _runner(request).store.get(run_id)  # 404 before the body
    body = await _edit_body(request)
    layout = body.layout.model_dump(mode="json")
    await _drivers(request).save_edit(run_id, layout, body.base_version)
    return await run_out(request, run_id)
