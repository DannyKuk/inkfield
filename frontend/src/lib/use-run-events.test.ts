import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useRunEvents } from "@/lib/use-run-events";

// A stand-in for the browser's EventSource that the test drives by hand.
class FakeEventSource {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  closed = false;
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
    const message = new MessageEvent(name, { data: JSON.stringify(data), lastEventId: id ? String(id) : "" });
    this.listeners.get(name)?.forEach((listener) => listener(message));
  }
  /** The connection dropped; `giveUp` is an HTTP error answer the browser does not retry. */
  fail(giveUp = false) {
    this.readyState = giveUp ? 2 : 0;
    this.onerror?.();
  }
}

const latest = () => FakeEventSource.instances.at(-1)!;
const QUESTION = {
  interrupt_id: "int-1",
  round: 1,
  question: "Which fix do you approve?",
  options: [{ id: "move_spawn_b", label: "Move spawn B 4 m up" }],
  skip: "skip",
};

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.stubGlobal("EventSource", FakeEventSource);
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

test("when the browser gives up, a new connection opens with backoff and replays are skipped", () => {
  const { result } = renderHook(() => useRunEvents("r1", { retryMs: 1000 }));
  act(() => latest().emit("stage_started", { stage: "read" }, 1));
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));

  act(() => latest().fail(true)); // e.g. a 502 while the server restarts
  expect(result.current.state).toBe("reconnecting");
  act(() => void vi.advanceTimersByTime(999));
  expect(FakeEventSource.instances).toHaveLength(1);
  act(() => void vi.advanceTimersByTime(1));
  expect(FakeEventSource.instances).toHaveLength(2);

  act(() => latest().fail(true)); // fails again: waits twice as long
  act(() => void vi.advanceTimersByTime(1999));
  expect(FakeEventSource.instances).toHaveLength(2);
  act(() => void vi.advanceTimersByTime(1));
  expect(FakeEventSource.instances).toHaveLength(3);

  act(() => latest().open());
  act(() => latest().emit("stage_started", { stage: "read" }, 1)); // replayed from the start
  act(() => latest().emit("stage_finished", { stage: "read" }, 2));
  act(() => latest().emit("stage_started", { stage: "check" }, 3));
  expect(result.current.events.map((e) => e.id)).toEqual([1, 2, 3]);
});

test("a question sent twice without an id (replay after a crash) is kept once", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("question", QUESTION));
  act(() => latest().emit("question", QUESTION));
  expect(result.current.events).toHaveLength(1);
});

test("an idle run's closing finished (no id) ends the stream", () => {
  const { result } = renderHook(() => useRunEvents("r1"));
  act(() => latest().emit("finished", { status: "stalled", cost_usd: 0.01 }));
  expect(result.current.ended).toMatchObject({ data: { status: "stalled" } });
  expect(result.current.state).toBe("closed");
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
