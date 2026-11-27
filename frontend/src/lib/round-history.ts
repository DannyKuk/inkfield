import { isFixRoundQuestion, type FixRoundKind, type RunEvent, type RunStage, type RunVersion } from "@/lib/api";

export type RoundOutcome = "approved" | "skipped" | "stopped";

export interface RoundEntry {
  round: number;
  /** What the round could change; null if its question was never seen. */
  kind: FixRoundKind | null;
  outcome: RoundOutcome;
  /** The chosen option's name; set when approved. */
  label: string | null;
  /** The chosen option's change cost; null if the option is unknown. */
  cost: number | null;
  /** The layout version an approval made. */
  version: number | null;
}

/**
 * One entry per answered fix round, oldest first: the stage log says what happened (an apply that
 * made a new layout version is an approval, one that did not is a skip, a scene right after the
 * answer is a stop), the version note names the option, and the round's question gives kind and cost.
 */
export function roundHistory(
  events: readonly RunEvent[],
  stages: readonly RunStage[],
  versions: readonly RunVersion[],
): RoundEntry[] {
  // A retried round asks again: the newest question of a round is the one that was answered.
  const asked = new Map<number, FixQuestion>();
  for (const event of events) {
    const question = event.event === "question" ? fixQuestion(event.data) : null;
    if (question) asked.set(question.round, question);
  }

  const entries: RoundEntry[] = [];
  stages.forEach((row, i) => {
    if (row.stage !== "approve" || row.outcome !== "done" || row.round === null) return;
    // A cancelled or failed row repeats the old layout version and its stage runs again.
    const next = stages.slice(i + 1).find((s) => s.outcome === "done");
    if (!next) return;
    const question = asked.get(row.round);
    const entry = { round: row.round, kind: question?.round_kind ?? null };
    if (next.stage === "scene") {
      entries.push({ ...entry, outcome: "stopped", label: null, cost: null, version: null });
    } else if (next.stage === "apply") {
      const made =
        next.layout_version !== null && next.layout_version !== row.layout_version
          ? versions.find((v) => v.version === next.layout_version)
          : undefined;
      if (!made) {
        entries.push({ ...entry, outcome: "skipped", label: null, cost: null, version: null });
        return;
      }
      // Labels are not unique: a cost is only known when exactly one option has the name.
      const same = question?.options.filter((o) => o.label === made.note) ?? [];
      entries.push({
        ...entry,
        outcome: "approved",
        label: made.note,
        cost: same.length === 1 && typeof same[0].cost === "number" ? same[0].cost : null,
        version: made.version,
      });
    }
    // anything else is a retry: the round runs again and its answer comes later
  });
  return entries;
}

type FixQuestion = Parameters<typeof isFixRoundQuestion>[0] & { round_kind: FixRoundKind; options: { label: string; cost?: unknown }[] };

function fixQuestion(question: Parameters<typeof isFixRoundQuestion>[0]): FixQuestion | null {
  return isFixRoundQuestion(question) && Array.isArray(question.options) ? question : null;
}
