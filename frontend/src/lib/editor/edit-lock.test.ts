import { expect, test } from "vitest";
import type { Question } from "@/lib/api";
import { editLock } from "./edit-lock";

const question = (kind?: string): Question => ({ interrupt_id: "q1", round: 1, question: "?", options: [], skip: "skip", kind });

test("nothing pending: no lock", () => {
  expect(editLock(null)).toBeNull();
});

test("a fix round says approve or skip; any other question says answer it", () => {
  expect(editLock(question("fix_round"))).toBe("Approve or skip the round first");
  expect(editLock(question("openings"))).toBe("Approve or keep the openings open first");
  expect(editLock(question("letters"))).toBe("Answer the question first");
  expect(editLock(question())).toBe("Answer the question first");
});
