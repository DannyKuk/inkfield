"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { ApiError, createApi, EVENT_NAMES, type Question, type RunEvent } from "@/lib/api";
import { isDemo } from "@/lib/demo";
import { demoEvents, subscribeDemo } from "@/lib/demo-api";

export type StreamState = "idle" | "connecting" | "open" | "reconnecting" | "closed" | "failed";

export interface RunEventsOptions {
  baseUrl?: string;
  /** First wait before opening a new connection after the browser gave up; doubles each time. */
  retryMs?: number;
  maxRetryMs?: number;
}

export interface RunEvents {
  /** `closed`: the run's last event came; `failed`: the run cannot be followed (see `error`). */
  state: StreamState;
  events: RunEvent[];
  /** The question the run waits on: the newest event, if it is a question. */
  question: Question | null;
  /** The last event once the run is over (`finished` or `error`). */
  ended: Extract<RunEvent, { event: "finished" | "error" }> | null;
  /** Why the stream cannot be followed, e.g. `run_not_found`. */
  error: ApiError | null;
  /** Opens the stream again after the run ended; a saved edit starts it once more. */
  reopen: () => void;
}

interface Snapshot {
  runId: string;
  state: StreamState;
  events: RunEvent[];
  error: ApiError | null;
}

const CLOSED = 2; // EventSource.readyState: the browser will not retry by itself

/** Follows a run's events; one connection lasts across questions and ends after `finished` or `error`. */
export function useRunEvents(runId: string | null, options: RunEventsOptions = {}): RunEvents {
  const { baseUrl, retryMs = 1000, maxRetryMs = 15000 } = options;
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  // What the run has shown so far, kept across reconnects and effect re-runs for the same run.
  const log = useRef<{ runId: string; events: RunEvent[] }>({ runId: "", events: [] });
  const [reopened, setReopened] = useState(0);
  const reopen = useCallback(() => setReopened((n) => n + 1), []);
  // The demo shows a saved run up to its step: no stream.
  const saved = useSyncExternalStore(
    subscribeDemo,
    () => (isDemo() && runId ? demoEvents(runId) : null),
    () => null,
  );

  useEffect(() => {
    if (!runId || isDemo()) return;
    if (log.current.runId !== runId) log.current = { runId, events: [] };
    const api = createApi({ baseUrl });
    let source: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let failures = 0;

    const publish = (state: StreamState, error: ApiError | null = null) =>
      setSnapshot({ runId, state, events: log.current.events, error });

    function receive(name: RunEvent["event"], message: MessageEvent<string>) {
      let data: unknown;
      try {
        data = JSON.parse(message.data);
      } catch {
        return;
      }
      const id = message.lastEventId ? Number(message.lastEventId) : undefined;
      const event = admit(log.current.events, { id, event: name, data } as RunEvent);
      if (!event) return;
      log.current.events = [...log.current.events, event];
      const ends = name === "finished" || name === "error";
      if (ends) {
        stopped = true;
        source?.close();
      }
      publish(ends ? "closed" : "open");
    }

    async function giveUpOrRetry() {
      // The browser cannot tell why it gave up: ask the API whether the run is there at all.
      try {
        await api.getRun(runId!);
      } catch (error) {
        if (stopped) return;
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          stopped = true;
          publish("failed", error);
          return;
        }
      }
      if (stopped) return;
      const wait = Math.min(retryMs * 2 ** failures, maxRetryMs);
      failures += 1;
      timer = setTimeout(connect, wait);
    }

    function connect() {
      const current = new EventSource(api.eventsUrl(runId!));
      source = current;
      current.onopen = () => {
        failures = 0;
        publish("open");
      };
      for (const name of EVENT_NAMES) {
        current.addEventListener(name, (message) => receive(name, message as MessageEvent<string>));
      }
      current.onerror = () => {
        if (stopped) return;
        publish("reconnecting");
        if (current.readyState !== CLOSED) return; // the browser reconnects and sends Last-Event-ID
        current.close();
        void giveUpOrRetry();
      };
    }

    // The server replays from the start; what is already shown is dropped by `admit`.
    if (isOver(log.current.events) && reopened === 0) {
      publish("closed");
    } else {
      if (reopened > 0) publish("connecting");
      connect();
    }
    return () => {
      stopped = true;
      clearTimeout(timer);
      source?.close();
    };
  }, [runId, baseUrl, retryMs, maxRetryMs, reopened]);

  const shown = useMemo<Snapshot | null>(
    () => (saved && runId ? { runId, state: isOver(saved) ? "closed" : "open", events: saved, error: null } : null),
    [saved, runId],
  );
  const mine = shown ?? (snapshot && snapshot.runId === runId ? snapshot : null);
  return useMemo(() => {
    const events = mine?.events ?? [];
    const last = events.at(-1);
    return {
      state: !runId ? "idle" : (mine?.state ?? "connecting"),
      events,
      question: last?.event === "question" ? last.data : null,
      ended: last?.event === "finished" || last?.event === "error" ? last : null,
      error: mine?.error ?? null,
      reopen,
    };
  }, [runId, mine, reopen]);
}

function isOver(events: RunEvent[]): boolean {
  const last = events.at(-1)?.event;
  return last === "finished" || last === "error";
}

/**
 * The event to add, or null for one already shown. A browser gives an event without an `id` the id
 * of the one before it, and a new connection replays from the start, so equal ids are compared by
 * content.
 */
function admit(events: RunEvent[], incoming: RunEvent): RunEvent | null {
  const newest = events.reduce((top, e) => Math.max(top, e.id ?? 0), 0);
  const id = incoming.id ?? newest;
  if (id > newest) return incoming;
  if (id < newest) return null;
  const known = [events.find((e) => e.id === id), events.at(-1)];
  if (known.some((e) => e && e.event === incoming.event && sameData(e.data, incoming.data))) {
    return null;
  }
  return { ...incoming, id: undefined }; // the id it shows belongs to the event before it
}

function sameData(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
