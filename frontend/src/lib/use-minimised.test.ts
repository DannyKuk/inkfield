import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { useMinimised } from "./use-minimised";

afterEach(() => vi.restoreAllMocks());

test("when storage is blocked the choice is kept in memory for the same run", () => {
  const blocked = () => {
    throw new Error("blocked");
  };
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
  vi.spyOn(Storage.prototype, "removeItem").mockImplementation(blocked);
  const first = renderHook(() => useMinimised("blocked-test", "run-a"));
  expect(first.result.current[0]).toBe(false);
  act(() => first.result.current[1](true));
  first.unmount();
  expect(renderHook(() => useMinimised("blocked-test", "run-a")).result.current[0]).toBe(true);
  expect(renderHook(() => useMinimised("blocked-test", "run-b")).result.current[0]).toBe(false);
});
