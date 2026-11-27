import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { Question } from "@/lib/api";
import { useStopFixing } from "./use-stop-fixing";

const fixRound = (id: string) =>
  ({ interrupt_id: id, kind: "fix_round", round: 1, question: "?", options: [], skip: "skip", stop: "stop" }) as unknown as Question;
const letters = { interrupt_id: "r", kind: "letters", round: 0, question: "?", options: [], skip: "skip" } as Question;

beforeEach(() => sessionStorage.clear());

test("a click is kept per run and answers the next fix-round question once", async () => {
  const answer = vi.fn().mockResolvedValue(true);
  const { result, rerender } = renderHook(({ q }) => useStopFixing("r1", q, null, answer), {
    initialProps: { q: null as Question | null },
  });
  act(() => result.current.request());
  expect(sessionStorage.getItem("stop-fixing:r1")).toBe("1");
  expect(answer).not.toHaveBeenCalled();
  rerender({ q: fixRound("q1") });
  rerender({ q: fixRound("q1") });
  expect(answer).toHaveBeenCalledTimes(1);
  expect(answer).toHaveBeenCalledWith("q1", "stop");
  expect(result.current.hideQuestion).toBe(true);
  await vi.waitFor(() => expect(sessionStorage.getItem("stop-fixing:r1")).toBeNull());
});

test("the stored click is cleared only when the stop answer is accepted", async () => {
  sessionStorage.setItem("stop-fixing:r1", "1");
  const refused = vi.fn().mockResolvedValue(false);
  renderHook(() => useStopFixing("r1", fixRound("old"), null, refused));
  await vi.waitFor(() => expect(refused).toHaveBeenCalledTimes(1));
  await Promise.resolve();
  expect(sessionStorage.getItem("stop-fixing:r1")).toBe("1");

  const accepted = vi.fn().mockResolvedValue(true);
  renderHook(() => useStopFixing("r1", fixRound("q2"), null, accepted));
  await vi.waitFor(() => expect(sessionStorage.getItem("stop-fixing:r1")).toBeNull());
});

test("a question that is not a fix round is left alone", () => {
  const answer = vi.fn().mockResolvedValue(true);
  const { result } = renderHook(() => useStopFixing("r1", letters, null, answer));
  act(() => result.current.request());
  expect(answer).not.toHaveBeenCalled();
  expect(result.current.hideQuestion).toBe(false);
});

test("a click stored by an earlier page load is picked up; another run's is not", () => {
  sessionStorage.setItem("stop-fixing:r1", "1");
  expect(renderHook(() => useStopFixing("r1", null, null, vi.fn().mockResolvedValue(true))).result.current.requested).toBe(true);
  expect(renderHook(() => useStopFixing("r2", null, null, vi.fn().mockResolvedValue(true))).result.current.requested).toBe(false);
});

test("cancel forgets the click, and a failed send shows the question", () => {
  const { result, rerender } = renderHook(
    ({ failed }) => useStopFixing("r1", fixRound("q1"), failed, vi.fn().mockResolvedValue(true)),
    { initialProps: { failed: null as string | null } },
  );
  act(() => result.current.request());
  expect(result.current.hideQuestion).toBe(true);
  rerender({ failed: "q1" });
  expect(result.current.hideQuestion).toBe(false);
  act(() => result.current.cancel());
  expect(result.current.requested).toBe(false);
  expect(sessionStorage.getItem("stop-fixing:r1")).toBeNull();
});

test("blocked storage does not break it", () => {
  const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  const { result } = renderHook(() => useStopFixing("r1", null, null, vi.fn().mockResolvedValue(true)));
  act(() => result.current.request());
  expect(result.current.requested).toBe(true);
  spy.mockRestore();
});
