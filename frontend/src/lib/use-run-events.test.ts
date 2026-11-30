import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useRunEvents } from "@/lib/use-run-events";

// A stand-in for the browser's EventSource that the test drives by hand. Like the real one,
// an event without an id gets the id of the one before it ("" before the first).
class FakeEventSource {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  closed = false;
  lastEventId = "";
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, ((m: MessageEvent<string>) => void)[]>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(name: string, listener: (m: MessageEvent<string>) => void) {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
  }
  close() {
    this.closed = true;
    this.readyState = 2;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  emit(name: string, data: unknown, id?: number) {
    if (id !== undefined) this.lastEventId = String(id);
    const message = new MessageEvent(name, {
      data: JSON.stringify(data),
      lastEventId: this.lastEventId,
    });
    this.listeners.get(name)?.forEach((listener) => listener(message));
  }
  /** The connection dropped; `giveUp` is an HTTP error answer the browser does not retry. */
  fail(giveUp = false) {
    this.readyState = giveUp ? 2 : 0;
    this.onerror?.();
  }
}

const latest = () => FakeEventSource.instances.at(-1)!;
const tick = (ms = 0) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
const QUESTION = {
  interrupt_id: "int-1",
  round: 1,
  question: "Which fix do you approve?",
  options: [{ id: "move_spawn_b", label: "Move spawn B 4 m up" }],
  skip: "skip",
};
const NOT_FOUND = { error: { code: "run_not_found", message: "no run with id r1" } };

// What GET /runs/{id} answers while the tests run; the stream tests do not care.
let runAnswer: () => Response | Promise<Response>;

beforeEach(() => {
  FakeEventSource.instances = [];
  runAnswer = () => Response.json({ id: "r1" });
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.stubGlobal("fetch", vi.fn(async () => runAnswer()));
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("connects to the run's stream and collects events in order", () => {
  const { result } = renderHook(() => useRunEvents("r1", { baseUrl: "http://api.test" }));
  expect(latest().url).toBe("http://api.test/runs/r1/events");
  expect(result.current.state).toBe("connecting");

  act(() => latest().open());
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("progress", { stage: "read", progress: 1 }, 2));

  expect(result.current.state).toBe("open");
  expect(result.current.events).toEqual([
    { id: 1, event: "stage_started", data: { stage: "read" } },
    { id: 2, event: "progress", data: { stage: "read", progress: 1 } },
  ]);
  expect(result.current.question).toBeNull();
});

test("a question is open until the next event; the stream stays open for the answer", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("question", QUESTION, 1));
  expect(result.current.question).toEqual(QUESTION);
  expect(result.current.state).not.toBe("closed");

  act(() => latest().emit("stage_started", { stage: "approve" }, 2));
  expect(result.current.question).toBeNull();
});

test("finished closes the stream and is the end of the run", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  const source = latest();
  act(() => source.emit("finished", { status: "done", cost_usd: 0 }, 5));

  expect(source.closed).toBe(true);
  expect(result.current.state).toBe("closed");
  expect(result.current.ended).toMatchObject({ event: "finished", data: { status: "done" } });
});

test("an error event ends the run as well", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("error", { stage: "check", message: "ValueError: boom" }, 3));
  expect(result.current.state).toBe("closed");
  expect(result.current.ended?.event).toBe("error");
});

test("a dropped connection is left to the browser, which resumes with Last-Event-ID", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().fail());

  expect(result.current.state).toBe("reconnecting");
  expect(FakeEventSource.instances).toHaveLength(1);
  act(() => latest().open());
  expect(result.current.state).toBe("open");
});

test("when the browser gives up, a new connection opens with backoff and replays are skipped", async () => {
  const { result } = renderHook(() => useRunEvents("r1", { retryMs: 1000 }));
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));

  act(() => latest().fail(true)); // e.g. a 502 while the server restarts
  await tick();
  expect(result.current.state).toBe("reconnecting");
  await tick(999);
  expect(FakeEventSource.instances).toHaveLength(1);
  await tick(1);
  expect(FakeEventSource.instances).toHaveLength(2);

  act(() => latest().fail(true)); // fails again: waits twice as long
  await tick();
  await tick(1999);
  expect(FakeEventSource.instances).toHaveLength(2);
  await tick(1);
  expect(FakeEventSource.instances).toHaveLength(3);

  act(() => latest().open());
  act(() => latest().emit("stage_started", { stage: "read" }, 1)); // replayed from the start
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));
  act(() => latest().emit("stage_started", { stage: "check" }, 3));
  expect(result.current.events.map((e) => e.id)).toEqual([1, 2, 3]);
});

test("an idle run's closing finished (no id, so the previous id) ends the stream", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));
  act(() => latest().emit("finished", { status: "stalled", cost_usd: 0.01 }));

  expect(latest().lastEventId).toBe("2");
  expect(result.current.ended).toMatchObject({ data: { status: "stalled" } });
  expect(result.current.state).toBe("closed");
  expect(latest().closed).toBe(true);
});

test("a re-sent open question (no id) shows, and shows once after every reconnect", async () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("stage_started", { stage: "approve" }, 4));
  act(() => latest().emit("question", QUESTION));
  expect(result.current.question).toEqual(QUESTION);

  act(() => latest().fail()); // the browser reconnects and the server sends it again
  act(() => latest().open());
  act(() => latest().emit("question", QUESTION));
  expect(result.current.events).toHaveLength(2);
  expect(result.current.question).toEqual(QUESTION);

  act(() => latest().fail(true)); // a fresh connection replays from the start
  await tick(1000);
  act(() => latest().open());
  act(() => latest().emit("stage_started", { stage: "approve" }, 4));
  act(() => latest().emit("question", QUESTION));
  expect(result.current.events).toHaveLength(2);
});

test("a replay after a stalled run's events adds nothing twice", async () => {
  const { result } = renderHook(() => useRunEvents("r1", { retryMs: 10 }));
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));
  act(() => latest().emit("question", QUESTION)); // sent from the checkpoint, no id
  act(() => latest().fail(true));
  await tick(10);

  for (const [name, data, id] of [
    ["stage_started", { stage: "read" }, 1],
    ["stage_finished", { stage: "read" }, 2],
    ["question", QUESTION, undefined],
  ] as const) {
    act(() => latest().emit(name, data, id));
  }
  expect(result.current.events.map((e) => e.event)).toEqual([
    "stage_started",
    "stage_finished",
    "question",
  ]);
});

test("a run that does not exist fails for good instead of retrying", async () => {
  runAnswer = () => Response.json(NOT_FOUND, { status: 404 });
  const { result } = renderHook(() => useRunEvents("r1", { retryMs: 100 }));
  act(() => latest().fail(true));
  await tick();

  expect(result.current.state).toBe("failed");
  expect(result.current.error).toMatchObject({ status: 404, code: "run_not_found" });
  await tick(60000);
  expect(FakeEventSource.instances).toHaveLength(1);
});

test("a server that cannot be asked either is retried", async () => {
  runAnswer = () => Promise.reject(new TypeError("Failed to fetch"));
  const { result } = renderHook(() => useRunEvents("r1", { retryMs: 100 }));
  act(() => latest().fail(true));
  await tick(100);

  expect(result.current.state).toBe("reconnecting");
  expect(result.current.error).toBeNull();
  expect(FakeEventSource.instances).toHaveLength(2);
});

test("the effect running again for the same run does not duplicate what was shown", () => {
  const { result, rerender } = renderHook(({ retryMs }) => useRunEvents("r1", { retryMs }), {
    initialProps: { retryMs: 1000 },
  });
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));

  rerender({ retryMs: 2000 });
  expect(FakeEventSource.instances).toHaveLength(2);
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));
  act(() => latest().emit("stage_started", { stage: "check" }, 3));
  expect(result.current.events.map((e) => e.id)).toEqual([1, 2, 3]);
});

test("another run starts from nothing; unmount closes the connection; no run, no connection", () => {
  const { result, rerender, unmount } = renderHook(({ id }) => useRunEvents(id), {
    initialProps: { id: "r1" as string | null },
  });
  const first = latest();
  act(() => first.emit("stage_started", { stage: "read" }, 1));

  rerender({ id: "r2" });
  expect(first.closed).toBe(true);
  expect(latest().url).toContain("/runs/r2/events");
  expect(result.current.events).toEqual([]);
  expect(result.current.state).toBe("connecting");

  rerender({ id: null });
  expect(result.current.state).toBe("idle");
  expect(FakeEventSource.instances).toHaveLength(2);

  rerender({ id: "r3" });
  const third = latest();
  unmount();
  expect(third.closed).toBe(true);
});

test("reopen follows a finished run again: the replay is dropped and the new events come in", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  const first = latest();
  act(() => first.emit("stage_started", { stage: "check" }, 1));
  act(() => first.emit("finished", { status: "done", cost_usd: 0 }, 2));
  expect(result.current.state).toBe("closed");

  act(() => result.current.reopen());
  const second = latest();
  expect(second).not.toBe(first);
  expect(first.closed).toBe(true);
  expect(result.current.state).toBe("connecting");

  // The server replays from the start; an old finished is only sent while nothing follows it.
  act(() => second.emit("stage_started", { stage: "check" }, 1));
  act(() => second.emit("finished", { status: "done", cost_usd: 0 }, 2));
  expect(result.current.events).toHaveLength(2);
  expect(result.current.state).not.toBe("closed");
  expect(second.closed).toBe(false);

  act(() => second.emit("edited", { version: 2 }, 3));
  act(() => second.emit("stage_started", { stage: "check" }, 4));
  expect(result.current.events.map((e) => e.event)).toEqual(["stage_started", "finished", "edited", "stage_started"]);
  expect(result.current.ended).toBeNull();

  act(() => second.emit("finished", { status: "done", cost_usd: 0 }, 5));
  expect(second.closed).toBe(true);
  expect(result.current.state).toBe("closed");
});

test("the stream listens for the edited event", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("edited", { version: 2 }, 1)); // reaches only a registered listener
  expect(result.current.events).toEqual([{ id: 1, event: "edited", data: { version: 2 } }]);
});
