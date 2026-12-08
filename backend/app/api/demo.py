"""Demo mode: the app only shows saved runs. Every write is refused, the saved runs are listed."""

import json
from typing import Any

from fastapi import APIRouter, Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.errors import ApiError, error_response

router = APIRouter()

READ_ONLY = {"GET", "HEAD", "OPTIONS"}
REFUSED = (
    "This is a demo: it only shows saved runs. Run the app yourself to upload a sketch "
    "or start a run."
)


class DemoReadOnlyMiddleware:
    """Refuses every method but a read, before any route reads a body."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in READ_ONLY:
            await error_response(403, "demo_read_only", REFUSED)(scope, receive, send)
            return
        await self.app(scope, receive, send)


@router.get("/demo")
def saved_runs(request: Request) -> dict[str, Any]:
    """The runs the demo ships with; 404 unless the demo switch is on."""
    settings = request.app.state.settings
    if settings.demo != "on":
        raise ApiError(404, "not_found", "not found")
    manifest = settings.demo_manifest
    return {"runs": json.loads(manifest.read_text()) if manifest.is_file() else []}
