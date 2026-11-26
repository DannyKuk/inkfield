"""GET /runs/{id}/events: the run's events over SSE, resumable with `Last-Event-ID`."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.agent.history import TERMINAL
from app.api.errors import ApiError

router = APIRouter()

WAITING_FOR_ANSWER = "question"


async def resume_point(
    run_id: str, request: Request, last_event_id: Annotated[str | None, Header()] = None
) -> int:
    """The id to continue after (0: from the start); also checks the run exists."""
    request.app.state.runner.store.get(run_id)
    if last_event_id is None or last_event_id == "":
        return 0
    if not last_event_id.isascii() or not last_event_id.isdigit():
        raise ApiError(400, "bad_last_event_id", "Last-Event-ID must be an event id (a number)")
    return int(last_event_id)


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def run_events(
    run_id: str, request: Request, after: Annotated[int, Depends(resume_point)]
) -> AsyncIterator[ServerSentEvent]:
    """Stored events after `Last-Event-ID`, then live ones, as `id`, `event` and JSON `data`.

    The stream stays open while the run works or waits for an answer and ends after
    `finished` or `error`, or when nothing more can come (a run stopped by a crash).
    """
    runner = request.app.state.runner
    drivers = request.app.state.drivers
    with runner.history.watch(run_id) as woken:
        while True:
            woken.clear()
            # No await between these reads, so no event or driver can slip in between them.
            busy = drivers.busy(run_id) or runner.is_active(run_id)
            events = runner.history.after(run_id, after)
            latest = runner.history.last(run_id)
            for event in events:
                after = event.id
                yield ServerSentEvent(data=event.data, event=event.event, id=str(event.id))
                if event.event in TERMINAL:
                    return
            if events:
                continue  # look again: more may have been stored while the last one was sent
            if not busy and (latest is None or latest.event != WAITING_FOR_ANSWER):
                return  # nothing is running and nothing waits for an answer: nothing will come
            await woken.wait()
