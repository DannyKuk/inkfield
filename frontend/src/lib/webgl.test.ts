import { afterEach, beforeEach, expect, test, vi } from "vitest";

// jsdom has no WebGL: each test decides what a canvas hands out.
const loseContext = vi.fn();
const contexts: Record<string, unknown> = {};
const getContext = vi.fn((kind: string) => contexts[kind] ?? null);

beforeEach(() => {
  vi.resetModules(); // the answer is remembered per page load
  for (const kind of Object.keys(contexts)) delete contexts[kind];
  loseContext.mockClear();
  getContext.mockClear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(getContext as never);
});
afterEach(() => vi.restoreAllMocks());

const fresh = async () => (await import("./webgl")).hasWebgl;
const gl = () => ({ getExtension: (name: string) => (name === "WEBGL_lose_context" ? { loseContext } : null) });

test("WebGL 2 counts, and the test context is freed at once", async () => {
  contexts.webgl2 = gl();
  const hasWebgl = await fresh();
  expect(hasWebgl()).toBe(true);
  expect(loseContext).toHaveBeenCalledOnce();
});

test("WebGL 1 alone does not count: three.js refuses it", async () => {
  contexts.webgl = gl();
  const hasWebgl = await fresh();
  expect(hasWebgl()).toBe(false);
  expect(getContext).not.toHaveBeenCalledWith("webgl");
});

test("a canvas that throws means no WebGL", async () => {
  getContext.mockImplementationOnce(() => {
    throw new Error("blocked");
  });
  expect((await fresh())()).toBe(false);
});

test("the answer is asked once per page", async () => {
  contexts.webgl2 = gl();
  const hasWebgl = await fresh();
  hasWebgl();
  hasWebgl();
  expect(getContext).toHaveBeenCalledOnce();
  expect(loseContext).toHaveBeenCalledOnce();
});
