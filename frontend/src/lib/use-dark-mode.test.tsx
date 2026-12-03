import { act, renderHook } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { afterEach, expect, test, vi } from "vitest";
import { useDarkMode } from "./use-dark-mode";

afterEach(() => {
  vi.unstubAllGlobals();
  document.documentElement.classList.remove("dark");
});

test("it follows the dark class on the page as it changes", async () => {
  const { result } = renderHook(() => useDarkMode());
  expect(result.current).toBe(false);
  await act(async () => document.documentElement.classList.add("dark"));
  expect(result.current).toBe(true);
  await act(async () => document.documentElement.classList.remove("dark"));
  expect(result.current).toBe(false);
});

test("a page that is dark from the start reads dark at once", () => {
  document.documentElement.classList.add("dark");
  expect(renderHook(() => useDarkMode()).result.current).toBe(true);
});

test("on the server, where there is no document, it is light", () => {
  vi.stubGlobal("document", undefined);
  function Probe() {
    return <p>{useDarkMode() ? "dark" : "light"}</p>;
  }
  expect(renderToString(<Probe />)).toContain("light");
});
