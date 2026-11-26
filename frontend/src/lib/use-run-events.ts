"use client";

import { useEffect, useMemo, useState } from "react";
import { createApi, EVENT_NAMES, type Question, type RunEvent } from "@/lib/api";

export type StreamState = "idle" | "connecting" | "open" | "reconnecting" | "closed";

export interface RunEventsOptions {
  baseUrl?: string;
  /** First wait before opening a new connection after the browser gave up; doubles each time. */
  retryMs?: number;
  maxRetryMs?: number;
}

export interface RunEvents {
  state: StreamState;
  events: RunEvent[];
  /** The question the run waits on: the newest event, if it is a question. */
  question: Question | null;
  /** The last event once the run is over (`finished` or `error`). */
  ended: Extract<RunEvent, { event: "finished" | "error" }> | null;
}

interface Store {
  runId: string;
  state: StreamState;
  events: RunEvent[];
}

const CLOSED = 2; // EventSource.readyState: the browser will not retry by itself

/** Follows a run's events; one connection lasts across questions and ends after `finished` or `error`. */
export function useRunEvents(runId: string | null, options: RunEventsOptions = {}): RunEvents {
  const { baseUrl, retryMs = 1000, maxRetryMs = 15000 } = options;
  const [store, setStore] = useState<Store | null>(null);

  useEffect(() => {
    if (!runId) return;
    const url = createApi({ baseUrl }).eventsUrl(runId);
    let source: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let lastId = 0;
    let failures = 0;

    const update = (change: (s: Store) => Store) =>
      setStore((prev) => change(prev?.runId === runId ? prev : { runId, state: "connecting", events: [] }));
    const setState = (state: StreamState) => update((s) => ({ ...s, state }));

    function receive(name: RunEvent["event"], message: MessageEvent<string>) {
      const id = message.lastEventId ? Number(message.lastEventId) : undefined;
      let data: unknown;
      try {
        data = JSON.parse(message.data);
      } catch {
        return;
      }
      const event = { id, event: name, data } as RunEvent;
      if (id !== undefined) {
        if (id <= lastId) return; // a fresh connection replays from the start
        lastId = id;
      }
      const ends = name === "finished" || name === "error";
      if (ends) {
        stopped = true;
        source?.close();
      }
      update((s) => {
        const last = s.events.at(-1);
        const again = id === undefined && last?.event === name && sameData(last.data, data);
        return {
          ...s,
          state: ends ? "closed" : s.state,
          events: again ? s.events : [...s.events, event],
        };
      });
    }

    function connect() {
      const current = new EventSource(url);
      source = current;
      current.onopen = () => {
        failures = 0;
        setState("open");
      };
      for (const name of EVENT_NAMES) {
        current.addEventListener(name, (message) => receive(name, message as MessageEvent<string>));
      }
      current.onerror = () => {
        if (stopped) return;
        setState("reconnecting");
        if (current.readyState !== CLOSED) return; // the browser reconnects and sends Last-Event-ID
        current.close();
        const wait = Math.min(retryMs * 2 ** failures, maxRetryMs);
        failures += 1;
        timer = setTimeout(connect, wait);
      };
    }

    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      source?.close();
    };
  }, [runId, baseUrl, retryMs, maxRetryMs]);

  const mine = store && store.runId === runId ? store : null;
  const events = useMemo(() => mine?.events ?? [], [mine]);
  return useMemo(() => {
    const last = events.at(-1);
    return {
      state: !runId ? "idle" : (mine?.state ?? "connecting"),
      events,
      question: last?.event === "question" ? last.data : null,
      ended: last?.event === "finished" || last?.event === "error" ? last : null,
    };
  }, [runId, mine, events]);
}

function sameData(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
