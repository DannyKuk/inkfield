import { ApiError } from "@/lib/api";
import { tooBigText } from "@/lib/editor/api-problem";

const KEPT = "Your edits are kept, so you can try again.";

/** What to tell the user when saving failed, in plain words. */
export function saveProblem(error: unknown): string {
  const tooBig = tooBigText(error);
  if (tooBig) return `${tooBig.problem} ${tooBig.fix} Your edits are kept, so you can save again.`;
  if (error instanceof ApiError) {
    if (error.code === "network_error") return `The server could not be reached. ${KEPT}`;
    if (error.status === 409) return `The map can't be saved now: ${error.message.replace(/\.$/, "")}. ${KEPT}`;
  }
  return `Something went wrong while saving. ${KEPT}`;
}
