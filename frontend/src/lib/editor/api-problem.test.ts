import { expect, test } from "vitest";
import { ApiError, createApi } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import answers from "./cap-errors.fixture.json";
import { isBusy, tooBigText } from "./api-problem";
import { saveProblem } from "./save-problem";

// The API's real answers to a map over each limit (a backend test keeps the file true).
type Answer = { status: number; body: { error: { code: string; message: string; details?: ApiError["details"] } } };
const answer = (name: keyof typeof answers) => {
  const { status, body } = answers[name] as Answer;
  return new ApiError(status, body.error.code, body.error.message, body.error.details);
};

const invalid = (loc: string[], message: string, type: string) =>
  new ApiError(422, "validation_error", "the request is not valid", [{ loc, message, type }]);

test("only a 503 busy is busy", () => {
  expect(isBusy(new ApiError(503, "busy", "the server is busy"))).toBe(true);
  expect(isBusy(new ApiError(500, "internal_error", "x"))).toBe(false);
  expect(isBusy(new ApiError(0, "network_error", "x"))).toBe(false);
  expect(isBusy(new Error("busy"))).toBe(false);
});

test.each([
  ["walls", "The map has 151 walls, and a map can have at most 150.", "Remove some."],
  ["covers", "The map has 101 covers, and a map can have at most 100.", "Remove some."],
  ["corners_on_one_cover", "The map has 66 corners on one cover, and a map can have at most 64.", "Remove some."],
  ["cover_corners_in_all", "The map has 448 cover corners in all, and a map can have at most 400.", "Remove some."],
  ["outside_points", "The map has 51 points marked as outside, and a map can have at most 50.", "Remove some."],
  ["side", "A map can be at most 250 m wide and 250 m deep.", "Make the map smaller."],
  ["too_large", "The map is too big to send (over 1 MB).", "Remove some walls or covers."],
] as const)("the API's %s answer is named in plain words with the next step", (name, problem, fix) => {
  expect(tooBigText(answer(name))).toEqual({ problem, fix });
});

test("other errors are not size problems", () => {
  expect(tooBigText(invalid(["layout", "version"], "Input should be 1", "literal_error"))).toBeNull();
  expect(tooBigText(new ApiError(503, "busy", "x"))).toBeNull();
  expect(tooBigText(new Error("x"))).toBeNull();
});

test("a save over a limit names it, the next step, and that the edits are kept", () => {
  expect(saveProblem(answer("walls"))).toBe(
    "The map has 151 walls, and a map can have at most 150. Remove some. Your edits are kept, so you can save again.",
  );
  expect(saveProblem(answer("side"))).toContain("Make the map smaller.");
});

test("the client turns the API's busy and over-limit answers into these errors", async () => {
  const layout = { version: 1 } as unknown as Layout;
  const replies = [
    Response.json({ error: { code: "busy", message: "the server is busy checking maps; try again shortly" } }, { status: 503 }),
    Response.json((answers.walls as Answer).body, { status: 422 }),
  ];
  const api = createApi({ baseUrl: "http://api.test", fetch: async () => replies.shift()! });
  expect(isBusy(await api.checkLayout(layout).catch((e) => e))).toBe(true);
  expect(tooBigText(await api.checkLayout(layout).catch((e) => e))?.problem).toBe(
    "The map has 151 walls, and a map can have at most 150.",
  );
});
