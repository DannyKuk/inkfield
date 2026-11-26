"""Background tasks that drive runs, so a closed browser tab never cancels a run."""

import asyncio
import logging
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
        if self.busy(run_id):
            raise RunConflict("run is already running")
        task = asyncio.create_task(self._drive(run_id, graph_input))
        self._tasks[run_id] = task
        task.add_done_callback(lambda done: self._forget(run_id, done))

    def _forget(self, run_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(run_id) is task:
            del self._tasks[run_id]

    async def _drive(self, run_id: str, graph_input: dict[str, Any] | Command) -> None:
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
