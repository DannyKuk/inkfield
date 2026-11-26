import { expect, test } from "vitest";
import type { Question } from "@/lib/api";
import { areaOf, candidates, imageSrc, letterProblems, questionKind } from "@/lib/question";

const question = (options: Question["options"], extra: object = {}): Question =>
  ({ interrupt_id: "q", round: 0, question: "?", skip: "skip", options, ...extra }) as Question;

test("kind: cutout pictures are letters, block and room is an area, the rest is a choice", () => {
  expect(questionKind(question([{ id: "c0", label: "1", image: "x" }]))).toBe("letters");
  expect(questionKind(question([{ id: "block", label: "B" }, { id: "room", label: "R" }]))).toBe("area");
  expect(questionKind(question([{ id: "move_x", label: "Move X", cost: 2 }]))).toBe("choice");
  expect(questionKind(question([]))).toBe("choice");
});

test("candidates read the reader's lean as a mark, ignoring anything else", () => {
  const list = candidates(
    question([
      { id: "a", label: "", image: "i", read: "a" },
      { id: "b", label: "", image: "i", read: "Other" },
      { id: "c", label: "", image: "i", read: "Z" },
      { id: "d", label: "", image: "i" },
    ]),
  );
  expect(list.map((c) => c.read)).toEqual(["A", "other", null, null]);
});

test("letter problems list what is missing and what is doubled", () => {
  expect(letterProblems({ a: "A", b: "B", c: "X", d: "other" })).toEqual({ missing: [], extra: [] });
  expect(letterProblems({ a: "A", b: "A" })).toEqual({ missing: ["B", "X"], extra: ["A"] });
});

test("area needs a closed outline of numbers, else it is ignored", () => {
  const ok = question([], { area: { polygon: [[0, 0], [1, 0], [1, 1]] } });
  expect(areaOf(ok)?.polygon).toHaveLength(3);
  expect(areaOf(question([], { area: { polygon: [[0, 0], [1, 0]] } }))).toBeNull();
  expect(areaOf(question([], { area: { polygon: [[0, 0], [1, "x"], [2, 2]] } }))).toBeNull();
  expect(areaOf(question([]))).toBeNull();
});

test("a picture address with a leading slash is read from the API", () => {
  expect(imageSrc("data:image/png;base64,AA")).toBe("data:image/png;base64,AA");
  expect(imageSrc("/runs/r1/crops/0.png")).toMatch(/^https?:\/\/.+\/runs\/r1\/crops\/0\.png$/);
});
