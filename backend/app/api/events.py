"""GET /runs/{id}/events: the run's events over SSE, resumable with `Last-Event-ID`."""

import asyncio
import signal
import threading
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.agent.history import TERMINAL
from app.api.errors import ApiError

router = APIRouter()

WAITING_FOR_ANSWER = "question"
MAX_EVENT_ID = 2**63 - 1  # SQLite integers


async def resume_point(
    run_id: str, request: Request, last_event_id: Annotated[str | None, Header()] = None
) -> int:
    """The id to continue after (0: from the start); also checks the run exists."""
    request.app.state.runner.store.get(run_id)
    if last_event_id is None or last_event_id == "":
        return 0
    if not last_event_id.isascii() or not last_event_id.isdigit():
        raise ApiError(400, "bad_last_event_id", "Last-Event-ID must be an event id (a number)")
    if int(last_event_id) > MAX_EVENT_ID:
        raise ApiError(400, "bad_last_event_id", "Last-Event-ID is larger than any event id")
    return int(last_event_id)


def stop_streams(app: FastAPI) -> None:
    """Ends every open event stream (they reconnect and resume on the next server)."""
    app.state.stopping.set()
    app.state.runner.history.wake_all()


def stop_streams_on_signal(app: FastAPI, loop: asyncio.AbstractEventLoop) -> Callable[[], None]:
    """Also ends the streams on SIGINT or SIGTERM, before the server waits for them.

    uvicorn waits for open responses before it shuts the app down, so an open stream would block
    Ctrl+C and reloads. Returns a function that puts the earlier handlers back.
    """
    if threading.current_thread() is not threading.main_thread():
        return lambda: None  # signal handlers can only be set from the main thread (not in tests)

    earlier = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}

    def make(previous: Any) -> Callable[[int, Any], None]:
        def handler(number: int, frame: Any) -> None:
            loop.call_soon_threadsafe(stop_streams, app)
            if callable(previous):
                previous(number, frame)

        return handler

    for sig, previous in earlier.items():
        signal.signal(sig, make(previous))

    def restore() -> None:
        for sig, previous in earlier.items():
            if signal.getsignal(sig) is not previous and previous is not None:
                signal.signal(sig, previous)

    return restore


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def run_events(
    run_id: str, request: Request, after: Annotated[int, Depends(resume_point)]
) -> AsyncIterator[ServerSentEvent]:
    """Stored events after `Last-Event-ID`, then live ones, as `id`, `event` and JSON `data`.

    A run with nothing running and no open question (crashed, or never started) gets a last
    `finished` event without an id, whose `status` says why (`stalled`, `queued`). A `finished`
    or `error` that later events follow ended a pass before an edit: it is skipped. The newest
    one is held while the run is busy, so the stream does not end on it while a save goes on.
    """
    runner = request.app.state.runner
    drivers = request.app.state.drivers
    stopping: asyncio.Event = request.app.state.stopping
    told = False  # the open question was sent from the checkpoint, not from the log
    with runner.history.watch(run_id) as woken:
        while not stopping.is_set():
            woken.clear()
            # No await between these reads, so no event or driver can slip in between them.
            busy = drivers.busy(run_id) or runner.is_active(run_id)
            events = runner.history.after(run_id, after)
            latest = runner.history.last(run_id)
            held = False
            for event in events:
                if event.event in TERMINAL:  # read afresh: a save may have come while we sent
                    newest = runner.history.last(run_id)
                    if newest and event.id != newest.id:
                        after = event.id  # an edit came after it: not the end
                        continue
                    if drivers.busy(run_id) or runner.is_active(run_id):
                        held = True  # a save may follow it; the driver's end wakes this loop
                        break
                after = event.id
                yield ServerSentEvent(data=event.data, event=event.event, id=str(event.id))
                if event.event in TERMINAL:
                    return
            if held:
                await woken.wait()
                continue
            if events:
                continue  # look again: more may have been stored while the last one was sent
            if not busy and not told and (latest is None or latest.event != WAITING_FOR_ANSWER):
                run = await runner.view(run_id)
                if run.question:  # waiting, but a crash lost the `question` event
                    told = True
                    yield ServerSentEvent(data=run.question, event="question")
                else:
                    done = {"status": run.status.value, "cost_usd": run.cost_usd}
                    yield ServerSentEvent(data=done, event="finished")
                    return
            await woken.wait()
