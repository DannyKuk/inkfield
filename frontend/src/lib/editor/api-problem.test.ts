import { expect, test } from "vitest";
import { ApiError, createApi } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { isBusy, tooBigText } from "./api-problem";
import { saveProblem } from "./save-problem";

const invalid = (...details: [string[], string, string][]) =>
  new ApiError(
    422,
    "validation_error",
    "the request is not valid",
    details.map(([loc, message, type]) => ({ loc, message, type })),
  );
const capped = (loc: string, message: string) => invalid([["layout", loc], `Value error, ${message}`, "value_error"]);

test("only a 503 busy is busy", () => {
  expect(isBusy(new ApiError(503, "busy", "the server is busy"))).toBe(true);
  expect(isBusy(new ApiError(500, "internal_error", "x"))).toBe(false);
  expect(isBusy(new ApiError(0, "network_error", "x"))).toBe(false);
  expect(isBusy(new Error("busy"))).toBe(false);
});

test.each([
  ["walls", "at most 150 walls; this has 151", "The map has 151 walls, and a map can have at most 150."],
  ["covers", "at most 100 covers; this has 101", "The map has 101 covers, and a map can have at most 100."],
  [
    "covers",
    "at most 400 cover points in all; this has 420",
    "The map has 420 cover corners in all, and a map can have at most 400.",
  ],
  [
    "covers",
    "at most 64 points in a cover; this has 90",
    "The map has 90 corners on one cover, and a map can have at most 64.",
  ],
])("the %s cap is named in plain words", (loc, message, text) => {
  expect(tooBigText(capped(loc, message))).toBe(text);
});

test("a side over the limit and a body over 1 MB are size problems too", () => {
  const side = invalid([["layout", "size_m", "0"], "Input should be less than or equal to 250", "less_than_equal"]);
  expect(tooBigText(side)).toBe("A map can be at most 250 m wide and 250 m deep.");
  expect(tooBigText(new ApiError(413, "too_large", "the layout is larger than 1 MB"))).toBe(
    "The map is too big to send (over 1 MB).",
  );
});

test("other errors are not size problems", () => {
  expect(tooBigText(invalid([["layout", "version"], "Input should be 1", "literal_error"]))).toBeNull();
  expect(tooBigText(new ApiError(503, "busy", "x"))).toBeNull();
  expect(tooBigText(new Error("x"))).toBeNull();
});

test("a save over a limit names it and keeps the edits", () => {
  const text = saveProblem(capped("walls", "at most 150 walls; this has 151"));
  expect(text).toContain("The map has 151 walls, and a map can have at most 150.");
  expect(text).toContain("Your edits are kept");
});

test("the real API's busy and over-limit answers come out of the client as these errors", async () => {
  const layout = { version: 1 } as unknown as Layout;
  const answers = [
    Response.json({ error: { code: "busy", message: "the server is busy checking maps; try again shortly" } }, { status: 503 }),
    Response.json(
      {
        error: {
          code: "validation_error",
          message: "the request is not valid",
          details: [{ loc: ["layout", "walls"], message: "Value error, at most 150 walls; this has 151", type: "value_error" }],
        },
      },
      { status: 422 },
    ),
  ];
  const api = createApi({ baseUrl: "http://api.test", fetch: async () => answers.shift()! });
  const busy = await api.checkLayout(layout).catch((e) => e);
  expect(isBusy(busy)).toBe(true);
  const big = await api.checkLayout(layout).catch((e) => e);
  expect(tooBigText(big)).toBe("The map has 151 walls, and a map can have at most 150.");
});
