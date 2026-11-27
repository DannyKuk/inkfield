"""Speed checks that survive a busy machine: CPU time, fresh state per run, a same-run baseline."""

import time
from collections.abc import Callable
from typing import Any


def reference_seconds() -> float:
    """CPU seconds of a fixed Python workload (about 6 ms idle): the unit a speed limit is in."""
    best = float("inf")
    for _ in range(5):
        start = time.process_time()
        sum(i * i for i in range(300_000))
        best = min(best, time.process_time() - start)
    return best


def best_cpu_seconds(
    run: Callable[[Any], Any], setup: Callable[[], Any], runs: int = 5
) -> tuple[float, Any]:
    """Best CPU time of `run(setup())` over `runs` runs, setup untimed, and the last result."""
    best, result = float("inf"), None
    for _ in range(runs):
        state = setup()
        start = time.process_time()
        result = run(state)
        best = min(best, time.process_time() - start)
    return best, result
