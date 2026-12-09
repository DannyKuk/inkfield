import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { Question } from "@/lib/api";
import { applyRealCss } from "@/test/real-css";
import { QuestionDialog } from "./question-dialog";

const letters: Question = {
  interrupt_id: "q-letters",
  round: 0,
  question: "Which mark is which?",
  skip: "skip",
  options: [
    { id: "c0", label: "Mark 1", image: "data:image/png;base64,AAAA", read: "A" },
    { id: "c1", label: "Mark 2", image: "data:image/png;base64,BBBB", read: "A" },
    { id: "c2", label: "Mark 3", image: "data:image/png;base64,CCCC", read: "X" },
  ],
};

const area: Question = {
  interrupt_id: "q-area",
  round: 0,
  question: "Is this a room or a solid block?",
  skip: "skip",
  options: [
    { id: "room", label: "Room with a missing door" },
    { id: "block", label: "Solid block" },
  ],
  ...({ area: { polygon: [[0, 0], [10, 0], [10, 6], [0, 6]], area_m2: 60 }, suggestion: "room" } as object),
};

// The real stylesheet is added after the render, so getComputedStyle sees the real cascade.
async function show(question: Question, sending: boolean) {
  render(<QuestionDialog question={question} open onOpenChange={() => {}} sending={sending} failed={false} onAnswer={vi.fn()} />);
  await applyRealCss(document.body);
}
const letterWall: Question = {
  interrupt_id: "q-wall",
  round: 0,
  question: "Does a wall touch any of these letters?",
  skip: "skip",
  options: [{ id: "c0", label: "A", image: "data:image/png;base64,AAAA", read: "A", skip_keeps: false }],
  ...({ kind: "letter_wall" } as object),
};

// jsdom does not evaluate media queries, so check the compiled rule text: media blocks, then the class, then the declaration.
function hasRule(cls: string, decl: string, ...media: string[]) {
  const css = Array.from(document.head.querySelectorAll("style")).map((t) => t.textContent).join("\n").replace(/\s+/g, " ");
  const esc = (t: string) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const selector = cls.replace(/[^\w-]/g, (c) => "\\" + c);
  return new RegExp(media.map((m) => `@media ${esc(m)} \\{ (?:.*?)`).join("") + `\\.${esc(selector)} \\{ ${esc(decl)}`).test(css);
}
const cursor = (el: Element) => getComputedStyle(el).cursor;
const group = (n: number) => screen.getByRole("group", { name: `Mark ${n}` });
const letter = (n: number, l: string) => Array.from(group(n).querySelectorAll("button")).find((b) => b.textContent === l)!;

afterEach(() => {
  cleanup();
  document.head.querySelectorAll("style").forEach((s) => s.remove());
});

test("enabled buttons and toggles get the hand pointer", async () => {
  await show(letters, false);
  expect(letter(1, "B")).toBeEnabled();
  expect(cursor(letter(1, "B"))).toBe("pointer");
  fireEvent.click(letter(2, "B"));
  const send = screen.getByRole("button", { name: "Send answer" });
  expect(send).toBeEnabled();
  expect(cursor(send)).toBe("pointer");
});

test("disabled buttons and toggles keep the arrow", async () => {
  await show(letters, true);
  expect(letter(1, "B")).toBeDisabled();
  expect(cursor(letter(1, "B"))).toBe("default");
  const send = screen.getByRole("button", { name: "Send answer" });
  expect(send).toBeDisabled();
  expect(cursor(send)).toBe("default");
});

test("choice cards: the hand when enabled, the arrow when disabled", async () => {
  await show(area, false);
  for (const card of screen.getAllByRole("radio")) expect(cursor(card)).toBe("pointer");
  cleanup();
  await show(area, true);
  for (const card of screen.getAllByRole("radio")) {
    expect(card).toBeDisabled();
    expect(cursor(card)).toBe("default");
  }
});

test("the Send bar of the mark question is pinned to the dialog's bottom", async () => {
  await show(letters, false);
  const bar = screen.getByRole("button", { name: "Send answer" }).closest('[data-slot="dialog-footer"]')!;
  expect(getComputedStyle(bar).position).toBe("sticky");
});

const css = () => [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("\n");

test("short windows (under 72 rem tall) shrink the mark crops; only tall ones keep the big crops", async () => {
  await show(letters, false);
  const row = screen.getByRole("group", { name: "Mark 1" }).closest("li")!;
  expect(row).toHaveClass("short:grid-cols-[8rem_1fr]", "xl:tall:grid-cols-[13rem_1fr]");
  expect(css()).toMatch(/@media \(height < 72rem\)[^@]*short\\:grid-cols-\\\[8rem_1fr\\\]/);
  expect(css()).toMatch(/@media \(height >= 72rem\)[^@]*tall\\:grid-cols-\\\[13rem_1fr\\\]/);
});

test("the area picture is capped at 34% of a short window's height and clips what overflows", async () => {
  await show({ ...area, ...({ image: "data:image/png;base64,AAAA" } as object) } as Question, false);
  const crop = screen.getByRole("img", { name: "The area, cut from your sketch" }).parentElement!;
  expect(crop).toHaveClass("short:max-h-[34dvh]");
  expect(hasRule("short:max-h-[34dvh]", "max-height: 34dvh", "(height < 72rem)")).toBe(true);
  expect(getComputedStyle(crop).overflow).toBe("clip");
});

test("the letter-wall crops are 9 rem on a short window and 13 rem only on a wide, tall one", async () => {
  await show(letterWall, false);
  const row = screen.getByRole("img", { name: /The A and the sketch round it/ }).parentElement!.parentElement!;
  expect(row).toHaveClass("short:grid-cols-[9rem_1fr_auto]", "xl:tall:grid-cols-[13rem_1fr_auto]");
  expect(hasRule("short:grid-cols-[9rem_1fr_auto]", "grid-template-columns: 9rem 1fr auto", "(height < 72rem)")).toBe(true);
  expect(hasRule("xl:tall:grid-cols-[13rem_1fr_auto]", "grid-template-columns: 13rem 1fr auto", "(width >= 80rem)", "(height >= 72rem)")).toBe(true);
});
