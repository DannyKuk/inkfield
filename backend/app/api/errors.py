"""Every error is JSON: `{"error": {"code": "...", "message": "...", "details": [...]}}`."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.agent.runs import InvalidAnswer, NoChange, RunConflict, RunNotFound
from app.uploads import UploadError

UPLOAD_STATUS = {
    "too_large": 413,
    "image_too_big": 413,
    "unsupported_type": 415,
    "corrupt_image": 422,
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(
    status: int, code: str, message: str, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"code": code, "message": message}
    if details:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status)


def _details(errors: Any) -> list[dict[str, Any]]:
    """Where and what, never the offending input (it may be a big or private body)."""
    return [
        {"loc": [str(part) for part in e["loc"]], "message": e["msg"], "type": e["type"]}
        for e in errors
    ]


def register_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message)

    @app.exception_handler(RunNotFound)
    async def _not_found(_: Request, exc: RunNotFound) -> JSONResponse:
        return error_response(404, "run_not_found", f"no run with id {exc}")

    @app.exception_handler(RunConflict)
    async def _conflict(_: Request, exc: RunConflict) -> JSONResponse:
        return error_response(409, "conflict", str(exc))

    @app.exception_handler(InvalidAnswer)
    async def _invalid_answer(_: Request, exc: InvalidAnswer) -> JSONResponse:
        return error_response(422, "invalid_answer", str(exc))

    @app.exception_handler(NoChange)
    async def _no_change(_: Request, exc: NoChange) -> JSONResponse:
        return error_response(422, "no_change", str(exc))

    @app.exception_handler(UploadError)
    async def _upload(_: Request, exc: UploadError) -> JSONResponse:
        return error_response(UPLOAD_STATUS.get(exc.code, 422), exc.code, str(exc))

    @app.exception_handler(RequestValidationError)
    async def _request_invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = _details(exc.errors())
        return error_response(422, "validation_error", "the request is not valid", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return error_response(exc.status_code, code, str(exc.detail))


class UnhandledErrorMiddleware:
    """Unhandled exception to a JSON 500 inside the CORS middleware, so it has the header."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            if started:
                raise
            logging.getLogger(__name__).exception("unhandled error")
            response = error_response(500, "internal_error", "the server hit an unexpected error")
            await response(scope, receive, send)
