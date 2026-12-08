"""FastAPI entry point. One server worker: run state lives in this process."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.runs import PipelineRunner
from app.api import demo, events, runs, usage
from app.api.checks import CheckPool
from app.api.drivers import RunDrivers
from app.api.errors import UnhandledErrorMiddleware, register_errors
from app.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings or get_settings()
        async with PipelineRunner.open(app.state.settings) as runner:
            await runner.reconcile()
            app.state.runner = runner
            app.state.drivers = RunDrivers(runner)
            app.state.stopping = asyncio.Event()
            app.state.checks = CheckPool()
            restore_signals = events.stop_streams_on_signal(app, asyncio.get_running_loop())
            try:
                yield
            finally:
                restore_signals()
                events.stop_streams(app)
                await app.state.drivers.shutdown()
                app.state.checks.shutdown()

    app = FastAPI(title="Map prototyper", lifespan=lifespan)
    app.add_middleware(UnhandledErrorMiddleware)
    if (settings or get_settings()).demo == "on":
        app.add_middleware(demo.DemoReadOnlyMiddleware)  # inside CORS: a refusal has the header
    app.add_middleware(
        CORSMiddleware,
        allow_origins=(settings or get_settings()).cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Length"],  # lets the viewer show download progress
    )
    register_errors(app)
    app.include_router(runs.router)
    app.include_router(events.router)
    app.include_router(usage.router)
    app.include_router(demo.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
