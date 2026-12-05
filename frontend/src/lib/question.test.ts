import { expect, test } from "vitest";
import type { Question } from "@/lib/api";
import fixture from "@/lib/fix-round.fixture.json";
import {
  areaOf,
  candidates,
  imageSrc,
  letterMap,
  letterMarks,
  letterProblems,
  normalizeQuestion,
  questionKind,
  questionNote,
  skipId,
} from "@/lib/question";

const question = (options: Question["options"], extra: object = {}): Question =>
  ({ interrupt_id: "q", round: 0, question: "?", skip: "skip", options, ...extra }) as Question;

test("kind: cutout pictures are letters, block and room is an area, the rest is a choice", () => {
  expect(questionKind(question([{ id: "c0", label: "1", image: "x" }]))).toBe("letters");
  expect(questionKind(question([{ id: "block", label: "B" }, { id: "room", label: "R" }]))).toBe("area");
  expect(questionKind(question([{ id: "move_x", label: "Move X", cost: 2 }]))).toBe("choice");
  expect(questionKind(question([]))).toBe("choice");
});

test("kind: a fix round with maps and numbers is cards; without them, or with no kind, plain choices", () => {
  const full = fixture.round1 as unknown as Question & Record<string, unknown>;
  const [card] = full.options as unknown as Record<string, unknown>[];
  const ask = (options: object[], extra: object = {}) =>
    questionKind({ ...full, options, ...extra } as unknown as Question);
  expect(ask([card])).toBe("fix_round");
  expect(ask([], { problem: "no_safe_change" })).toBe("fix_round");
  expect(ask([{ id: "m", label: "M" }])).toBe("choice");
  expect(questionKind(question([card as unknown as Question["options"][number]]))).toBe("choice");
  // Anything the cards read that is missing or the wrong shape sends the question to plain choices.
  expect(ask([{ ...card, before: {} }])).toBe("choice");
  expect(ask([{ ...card, after: { ...(card.after as object), walls: [{ a: [1, 2] }] } }])).toBe("choice");
  expect(ask([{ ...card, normal: {} }])).toBe("choice");
  expect(ask([{ ...card, fixes: "3" }])).toBe("choice");
  expect(ask([{ ...card, cost: "2" }])).toBe("choice");
  expect(ask([{ ...card, reason: undefined }])).toBe("choice");
  expect(ask([null as unknown as object])).toBe("choice");
  expect(ask([card], { failing: undefined })).toBe("choice");
  expect(ask([card], { rounds: undefined })).toBe("choice");
});

test("kind: the Openings question with fence cards is cards; without a card or the numbers, plain choices", () => {
  const [card] = (fixture.round1 as unknown as { options: object[] }).options;
  const ask = (options: object[], extra: object = {}) =>
    questionKind({ ...question([]), kind: "openings", failing: [], stop: null, ...extra, options } as unknown as Question);
  expect(ask([{ ...card, id: "fence_1" }])).toBe("openings");
  expect(ask([])).toBe("choice");
  expect(ask([{ ...card, normal: {} }])).toBe("choice");
  expect(ask([card], { failing: undefined })).toBe("choice");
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
  expect(candidates(question([{ id: "e", label: "", image: "i", context_image: "w" }]))[0].contextImage).toBe("w");
});

test("letter marks read the letter and whether skip keeps the wall, ignoring anything else", () => {
  const marks = letterMarks(
    question([
      { id: "c3", label: "A", image: "i", skip_keeps: true },
      { id: "c5", label: "", image: "i", skip_keeps: "yes" },
    ]),
  );
  expect(marks).toEqual([
    { id: "c3", letter: "A", image: "i", contextImage: "", skipKeeps: true },
    { id: "c5", letter: "c5", image: "i", contextImage: "", skipKeeps: false },
  ]);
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

test("an area's gaps and walls are segments; a malformed one is left out", () => {
  const segs = [[[0, 0], [1, 0]], [[0, 0]], [[0, 0], [1, "x"]], "x"];
  const area = areaOf(question([], { area: { polygon: [[0, 0], [1, 0], [1, 1]], gaps: segs, walls: [segs[0]] } }));
  expect(area?.gaps).toEqual([[[0, 0], [1, 0]]]);
  expect(area?.walls).toEqual([[[0, 0], [1, 0]]]);
  expect(areaOf(question([], { area: { polygon: [[0, 0], [1, 0], [1, 1]] } }))?.gaps).toEqual([]);
});

test("a picture address with a leading slash is read from the API", () => {
  expect(imageSrc("data:image/png;base64,AA")).toBe("data:image/png;base64,AA");
  expect(imageSrc("/runs/r1/crops/0.png")).toMatch(/^https?:\/\/.+\/runs\/r1\/crops\/0\.png$/);
});

test("the server's kind wins; without one the options decide", () => {
  const options = [{ id: "c0", label: "1" }];
  expect(questionKind(question(options, { kind: "letters" }))).toBe("letters");
  expect(questionKind(question(options, { kind: "block_or_room" }))).toBe("area");
  expect(questionKind(question(options, { kind: "outside" }))).toBe("outside");
  expect(questionKind(question(options, { kind: "outside_clash" }))).toBe("outside");
  expect(questionKind(question(options, { kind: "writing" }))).toBe("writing");
  expect(questionKind(question([], { kind: "writing" }))).toBe("choice");
  expect(questionKind(question([{ id: "c0", label: "A", image: "x" }], { kind: "letter_wall" }))).toBe(
    "letter_wall",
  );
  expect(questionKind(question([], { kind: "letters" }))).toBe("choice");
  expect(questionKind(question([], { kind: "letter_wall" }))).toBe("choice");
  expect(questionKind(question([{ id: "c0", label: "1", image: "" }]))).toBe("choice");
});

test("area is found on the options when the question has none", () => {
  const area = { polygon: [[0, 0], [1, 0], [1, 1]], area_m2: 3 };
  const q = question([{ id: "room", label: "r" }, { id: "block", label: "b", area }]);
  expect(areaOf(q)).toEqual({ polygon: [[0, 0], [1, 0], [1, 1]], areaM2: 3, gaps: [], walls: [] });
});

test("an area keeps its well-formed other areas; a note is read when sent", () => {
  const good = [[2, 0], [3, 0], [3, 1]];
  const others = [{ polygon: good, area_m2: 48.5, label: "49\u00a0m²" }, { polygon: [[0, 0], [1, "x"], [1, 1]] }, { polygon: [[0, 0], [1, 0]] }, 5];
  const q = question([{ id: "outside", label: "o", area: { polygon: [[0, 0], [1, 0], [1, 1]], others } }]);
  expect(areaOf(q)?.others).toEqual([{ polygon: good, areaM2: 48.5, label: "49\u00a0m²" }]);
  expect(areaOf(question([{ id: "o", label: "o", area: { polygon: [[0, 0], [1, 0], [1, 1]] } }]))?.others).toBeUndefined();
  expect(questionNote(question([], { note: "You said so." }))).toBe("You said so.");
  expect(questionNote(question([]))).toBeNull();
});

test("a malformed question becomes a total one", () => {
  for (const raw of [null, undefined, 5, "x", {}, { options: "no" }, { options: [null, 3, { label: "no id" }] }]) {
    const q = normalizeQuestion(raw);
    expect(q.options).toEqual([]);
    expect(q.skip).toBe("");
    expect(skipId(q)).toBeNull();
    expect(questionKind(q)).toBe("choice");
    expect(candidates(q)).toEqual([]);
    expect(areaOf(q)).toBeNull();
  }
  const q = normalizeQuestion({ interrupt_id: "q", options: [{ id: "a" }], skip: "skip" });
  expect(q.options[0].label).toBe("a");
  expect(skipId(q)).toBe("skip");
});

test("candidates read where a mark sits and its size; letterMap reads the sheet and its walls", () => {
  const [on, off] = candidates(
    question([
      { id: "a", label: "", image: "i", position: [12.5, 30], radius: 1.4 },
      { id: "b", label: "", image: "i", position: "x", radius: -1 },
    ]),
  );
  expect([on.at, on.radius]).toEqual([[12.5, 30], 1.4]);
  expect([off.at, off.radius]).toEqual([null, 0]);

  const walls = [[[0, 0], [80, 0]], "bad", [[1, 1]]];
  expect(letterMap(question([], { size_m: [80, 60], walls }))).toEqual({ size: [80, 60], walls: [[[0, 0], [80, 0]]] });
  expect(letterMap(question([], { size_m: [80, 60] }))).toEqual({ size: [80, 60], walls: [] });
  expect(letterMap(question([], { walls }))).toBeNull();
  expect(letterMap(question([], { size_m: [0, 60] }))).toBeNull();
});
