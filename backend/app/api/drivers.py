"""Background tasks that drive runs, so a closed browser tab never cancels a run."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

from langgraph.types import Command

from app.agent.runs import PipelineRunner, RunConflict

log = logging.getLogger(__name__)


class RunDrivers:
    def __init__(self, runner: PipelineRunner) -> None:
        self.runner = runner
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def busy(self, run_id: str) -> bool:
        task = self._tasks.get(run_id)
        return task is not None and not task.done()

    def start(self, run_id: str, graph_input: dict[str, Any] | Command) -> None:
        """Runs the graph in the background. Claims the run at once, so a double call is refused."""
        self._claim(run_id, self._drive(run_id, graph_input))

    async def save_edit(self, run_id: str, layout: dict[str, Any], base_version: int) -> int:
        """Saves an edit and runs the graph from `check` in the background; returns the version.

        Refused before claiming when the run cannot take it, so a refused save never holds the
        run; checked again inside the claimed task before anything is written.
        """
        busy = self.busy(run_id) or self.runner.is_active(run_id)
        await self.runner.check_edit(run_id, base_version, busy)
        written: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        self._claim(run_id, self._save(run_id, layout, base_version, written))
        return await asyncio.shield(written)  # a client gone does not stop the claimed job

    def _claim(self, run_id: str, job: Coroutine[Any, Any, None]) -> None:
        if self.busy(run_id):
            job.close()
            raise RunConflict("run is already running")
        task = asyncio.create_task(job)
        self._tasks[run_id] = task
        task.add_done_callback(lambda done: self._forget(run_id, done))

    def _forget(self, run_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(run_id) is task:
            del self._tasks[run_id]
        self.runner.history.wake(run_id)  # streams holding a last event look again

    async def _save(
        self, run_id: str, layout: dict[str, Any], base: int, written: asyncio.Future[int]
    ) -> None:
        def saved(version: int) -> None:  # the checkpoint holds it: the save has happened
            if not written.done():
                written.set_result(version)

        try:
            await self.runner.save_edit(run_id, layout, base, saved)
        except asyncio.CancelledError:
            written.cancel()  # no-op once saved: the run then waits as `stalled` at check
            raise
        except Exception as error:
            if not written.done():  # refused, or the checkpoint write failed: nothing was saved
                written.set_exception(error)
                return
            log.exception("run %s: the edit was saved, a later step failed", run_id)
        await self._drive(run_id, None)

    async def _drive(self, run_id: str, graph_input: dict[str, Any] | Command | None) -> None:
        try:
            async for _event, _data in self.runner.events(run_id, graph_input):
                pass  # the one place live events pass by
        except Exception as error:  # the runner already marked the run failed
            log.warning("run %s failed: %s", run_id, type(error).__name__)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
