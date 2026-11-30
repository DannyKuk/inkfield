import type { Question } from "@/lib/api";
import { isFixRoundQuestion } from "@/lib/api";

/** Why the map can't be saved while the run waits on the user; null when nothing is pending. */
export function editLock(question: Question | null): string | null {
  if (!question) return null;
  return isFixRoundQuestion(question) ? "Approve or skip the round first" : "Answer the question first";
}
