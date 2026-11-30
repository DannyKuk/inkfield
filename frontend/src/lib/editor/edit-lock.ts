import type { Question } from "@/lib/api";
import { isFixRoundQuestion } from "@/lib/api";

/** Why the map can't be saved while the run waits on the user; null when nothing is pending. */
export function editLock(question: Question | null): string | null {
  if (!question) return null;
  if (isFixRoundQuestion(question)) return "Approve or skip the round first";
  if (question.kind === "openings") return "Approve or keep the openings open first";
  return "Answer the question first";
}
