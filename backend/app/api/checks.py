"""Layout checks get a small thread pool of their own, so heavy ones wait there."""

import asyncio
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

from app.api.errors import ApiError

CHECK_WORKERS = 2  # one heavy check leaves a thread for the editor's next one
CHECK_WAITING = 4  # checks that may wait for a thread; more are refused


class CheckPool:
    def __init__(self, workers: int = CHECK_WORKERS, waiting: int = CHECK_WAITING) -> None:
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="check")
        self._limit = workers + waiting
        self._taken = 0
        self._lock = threading.Lock()

    async def run[T](self, fn: Callable[..., T], *args: object) -> T:
        """`fn(*args)` on a pool thread; a busy pool is a 503 at once."""
        with self._lock:
            if self._taken >= self._limit:
                raise ApiError(503, "busy", "the server is busy checking maps; try again shortly")
            self._taken += 1
        # Freed when the work ends, not when the request goes: a running thread can't be stopped.
        future = self._executor.submit(fn, *args)
        future.add_done_callback(self._free)
        # A request that goes away drops its check if it has not started yet.
        return await asyncio.wrap_future(future)

    def _free(self, _: Future) -> None:
        with self._lock:
            self._taken -= 1

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
