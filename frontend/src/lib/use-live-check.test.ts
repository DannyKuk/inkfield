import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError, type LayoutCheck } from "@/lib/api";
import type { Draft } from "@/lib/editor";
import type { Layout } from "@/lib/layout";
import { BUSY_RETRY_MS, CHECK_DELAY_MS, useLiveCheck } from "./use-live-check";

const draft = (walls = 1): Draft => ({
  version: 1,
  size_m: [80, 60],
  walls: Array.from({ length: walls }, (_, i) => ({ a: [10, 10 + i], b: [30, 10 + i] })),
  covers: [],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
});
const answer = (passed: boolean): LayoutCheck => ({ passed, rules: [] });

type Call = { layout: Layout; signal: AbortSignal; resolve: (c: LayoutCheck) => void; reject: () => void; fail: (e: Error) => void };
let calls: Call[];
const check = vi.fn(
  (layout: Layout, signal: AbortSignal) =>
    new Promise<LayoutCheck>((resolve, reject) => {
      calls.push({ layout, signal, resolve, reject: () => reject(new Error("down")), fail: reject });
    }),
);
const wait = (ms: number) => act(async () => void vi.advanceTimersByTime(ms));

beforeEach(() => {
  vi.useFakeTimers();
  calls = [];
  check.mockClear();
});
afterEach(() => vi.useRealTimers());

test("asks about 300 ms after the last edit, once", async () => {
  const { rerender } = renderHook(({ d }) => useLiveCheck(d, check), { initialProps: { d: draft(1) } });
  await wait(CHECK_DELAY_MS - 1);
  expect(check).not.toHaveBeenCalled();
  rerender({ d: draft(2) });
  await wait(CHECK_DELAY_MS - 1); // the second edit restarted the wait
  expect(check).not.toHaveBeenCalled();
  await wait(1);
  expect(check).toHaveBeenCalledTimes(1);
  expect(calls[0].layout.walls).toHaveLength(2);
});

test("an answer that arrives after a newer edit is ignored", async () => {
  const first = draft(1);
  const { result, rerender } = renderHook(({ d }) => useLiveCheck(d, check), { initialProps: { d: first } });
  await wait(CHECK_DELAY_MS);
  expect(calls).toHaveLength(1);
  rerender({ d: draft(2) }); // an edit while the first answer is on its way
  expect(calls[0].signal.aborted).toBe(true);
  await act(async () => calls[0].resolve(answer(false)));
  expect(result.current).toMatchObject({ state: "checking", last: null });
  await wait(CHECK_DELAY_MS);
  expect(calls).toHaveLength(2);
  await act(async () => calls[1].resolve(answer(true)));
  expect(result.current).toMatchObject({ state: "done", check: { passed: true } });
});

test("an older answer that comes in after the newer one does not replace it", async () => {
  const { result, rerender } = renderHook(({ d }) => useLiveCheck(d, check), { initialProps: { d: draft(1) } });
  await wait(CHECK_DELAY_MS);
  rerender({ d: draft(2) });
  await wait(CHECK_DELAY_MS);
  await act(async () => calls[1].resolve(answer(true)));
  await act(async () => calls[0].resolve(answer(false)));
  expect(result.current).toMatchObject({ state: "done", check: { passed: true } });
});

test("the last answer stays while the next one is checked", async () => {
  const { result, rerender } = renderHook(({ d }) => useLiveCheck(d, check), { initialProps: { d: draft(1) } });
  await wait(CHECK_DELAY_MS);
  await act(async () => calls[0].resolve(answer(true)));
  rerender({ d: draft(2) });
  expect(result.current).toMatchObject({ state: "checking", last: { passed: true } });
});

test("asks nothing while a marker is missing", async () => {
  const noX = { ...draft(1), markers: { spawn_a: [18, 26], spawn_b: [47, 19] } } as Draft;
  const { result } = renderHook(() => useLiveCheck(noX, check));
  await wait(CHECK_DELAY_MS * 3);
  expect(check).not.toHaveBeenCalled();
  expect(result.current.state).toBe("missing");
});

const busy = () => new ApiError(503, "busy", "the server is busy checking maps; try again shortly");
const tooMany = () =>
  new ApiError(422, "validation_error", "the request is not valid", [
    { loc: ["layout", "walls"], message: "Value error, at most 150 walls; this has 151", type: "value_error" },
  ]);
const same = draft(1);
const refuse = (call: Call, error: Error) => act(async () => call.fail(error));

test("a busy server is asked again after a wait, one request at a time", async () => {
  const { result } = renderHook(() => useLiveCheck(same, check));
  await wait(CHECK_DELAY_MS);
  await refuse(calls[0], busy());
  expect(result.current).toMatchObject({ state: "busy" });
  await wait(BUSY_RETRY_MS[0] - 1);
  expect(calls).toHaveLength(1); // nothing is sent while it waits
  await wait(1);
  expect(calls).toHaveLength(2);
  await refuse(calls[1], busy());
  await wait(BUSY_RETRY_MS[0]); // the wait grows: the same time is not enough now
  expect(calls).toHaveLength(2);
  await wait(BUSY_RETRY_MS[1] - BUSY_RETRY_MS[0]);
  expect(calls).toHaveLength(3);
  await act(async () => calls[2].resolve(answer(true)));
  expect(result.current).toMatchObject({ state: "done", check: { passed: true } });
  await wait(60_000);
  expect(calls).toHaveLength(3);
});

test("the last rules stay on screen while the server is busy", async () => {
  const { result, rerender } = renderHook(({ d }) => useLiveCheck(d, check), { initialProps: { d: draft(1) } });
  await wait(CHECK_DELAY_MS);
  await act(async () => calls[0].resolve(answer(true)));
  rerender({ d: draft(2) });
  await wait(CHECK_DELAY_MS);
  await refuse(calls[1], busy());
  expect(result.current).toMatchObject({ state: "busy", last: { passed: true } });
});

test("an edit while the server is busy drops the waiting retry and asks about the new map", async () => {
  const { rerender } = renderHook(({ d }) => useLiveCheck(d, check), { initialProps: { d: draft(1) } });
  await wait(CHECK_DELAY_MS);
  await refuse(calls[0], busy());
  rerender({ d: draft(2) });
  await wait(CHECK_DELAY_MS);
  expect(calls).toHaveLength(2);
  expect(calls[1].layout.walls).toHaveLength(2);
  await wait(60_000); // the old retry never comes
  expect(calls).toHaveLength(2);
});

test("a server that stays busy is given up on after the last wait, and Try again asks anew", async () => {
  const { result } = renderHook(() => useLiveCheck(same, check));
  await wait(CHECK_DELAY_MS);
  for (const [i, ms] of BUSY_RETRY_MS.entries()) {
    await refuse(calls[i], busy());
    await wait(ms);
  }
  expect(calls).toHaveLength(BUSY_RETRY_MS.length + 1);
  await refuse(calls[BUSY_RETRY_MS.length], busy());
  expect(result.current).toMatchObject({ state: "failed", busy: true, tooBig: null });
  await wait(60_000);
  expect(calls).toHaveLength(BUSY_RETRY_MS.length + 1);
  act(() => result.current.retry());
  await wait(CHECK_DELAY_MS);
  expect(calls).toHaveLength(BUSY_RETRY_MS.length + 2);
});

test("a map over a size limit fails at once with the limit named, and is not retried", async () => {
  const { result } = renderHook(() => useLiveCheck(same, check));
  await wait(CHECK_DELAY_MS);
  await refuse(calls[0], tooMany());
  expect(result.current).toMatchObject({
    state: "failed",
    busy: false,
    tooBig: { problem: "The map has 151 walls, and a map can have at most 150.", fix: "Remove some." },
  });
  await wait(60_000);
  expect(calls).toHaveLength(1);
});

test("a failed check is reported, and retry asks again", async () => {
  const { result } = renderHook(() => useLiveCheck(same, check));
  await wait(CHECK_DELAY_MS);
  await act(async () => calls[0].reject());
  expect(result.current.state).toBe("failed");
  act(() => result.current.retry());
  expect(result.current.state).toBe("checking");
  await wait(CHECK_DELAY_MS);
  expect(calls).toHaveLength(2);
});
