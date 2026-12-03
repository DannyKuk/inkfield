import { expect, test } from "vitest";
import type { Layout } from "@/lib/layout";
import { modelLayout, NO_CARD, pointAt, previewOf, type CardEvent } from "./card-preview";

const layout = (version: number) => ({ version, size_m: [10, 10], walls: [], covers: [], markers: {} }) as unknown as Layout;
const NOW = layout(1);
const OPTIONS: { id: string; label: string; after: Layout }[] = [
  { id: "option_1", label: "Move spawn B 4 m up", after: layout(2) },
  { id: "option_2", label: "Move spawn A 3 m left", after: layout(3) },
];

const walk = (...events: CardEvent[]) => events.reduce(pointAt, NO_CARD);
const shown = (...events: CardEvent[]) => modelLayout(NOW, previewOf(walk(...events), OPTIONS))?.version;

test("no card held: the model shows the map as it is", () => {
  expect(previewOf(NO_CARD, OPTIONS)).toBeNull();
  expect(shown()).toBe(1);
});

test("hovering a card shows its After; leaving it shows Now again", () => {
  expect(previewOf(walk({ type: "enter", id: "option_2" }), OPTIONS)).toEqual({ id: "option_2", label: "Move spawn A 3 m left", layout: OPTIONS[1].after });
  expect(shown({ type: "enter", id: "option_2" }, { type: "leave", id: "option_2" })).toBe(1);
});

test("focus works the same, for the keyboard", () => {
  expect(shown({ type: "focus", id: "option_1" })).toBe(2);
  expect(shown({ type: "focus", id: "option_1" }, { type: "blur", id: "option_1" })).toBe(1);
});

test("the hovered card wins over the focused one, and leaving it falls back to the focused one", () => {
  const both: CardEvent[] = [{ type: "focus", id: "option_1" }, { type: "enter", id: "option_2" }];
  expect(shown(...both)).toBe(3);
  expect(shown(...both, { type: "leave", id: "option_2" })).toBe(2);
});

test("a late leave or blur of another card does not clear the one held now", () => {
  expect(shown({ type: "enter", id: "option_1" }, { type: "enter", id: "option_2" }, { type: "leave", id: "option_1" })).toBe(3);
  expect(shown({ type: "focus", id: "option_1" }, { type: "focus", id: "option_2" }, { type: "blur", id: "option_1" })).toBe(3);
});

test("dropping focus forgets the focused card and keeps the hovered one", () => {
  expect(shown({ type: "focus", id: "option_1" }, { type: "drop_focus" })).toBe(1);
  expect(shown({ type: "focus", id: "option_1" }, { type: "enter", id: "option_2" }, { type: "drop_focus" })).toBe(3);
  expect(pointAt(NO_CARD, { type: "drop_focus" })).toBe(NO_CARD);
});

test("an id that is no card shows Now; no map yet stays none", () => {
  expect(shown({ type: "enter", id: "skip" })).toBe(1);
  expect(modelLayout(null, null)).toBeNull();
  expect(modelLayout(null, undefined)).toBeNull();
});
