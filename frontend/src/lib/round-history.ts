import { isFixRoundQuestion, isSuggestionsQuestion, type FixRoundKind, type FixRoundQuestion, type RunEvent, type RunStage, type RunVersion, type TriedIdea } from "@/lib/api";

/** `left_open`: the user said No to an extra round for the open suggestions. */
export type RoundOutcome = "approved" | "skipped" | "stopped" | "left_open";

/** The Openings card that fences every opening at once. */
export const FENCE_ALL = "fence_all";

/** That card's line in the history: "all fenced", or "2 of 3 fenced" when some couldn't be. */
export function allFenced(label: string | null): string {
  const some = label?.match(/^Fence (\d+) of the (\d+) openings$/);
  return some ? `${some[1]} of ${some[2]} fenced` : "all fenced";
}

/** "rule 8", "rules 8 and 11". */
export function rulesText(ids: readonly number[]): string {
  if (ids.length <= 1) return ids.length ? `rule ${ids[0]}` : "rules";
  return `rules ${ids.slice(0, -1).join(", ")} and ${ids[ids.length - 1]}`;
}

export interface RoundEntry {
  round: number;
  /** What the round could change; null if its question was never seen. */
  kind: FixRoundKind | null;
  outcome: RoundOutcome;
  /** The chosen option's name; set when approved. */
  label: string | null;
  /** The chosen option's id; set when approved. */
  option: string | null;
  /** The chosen option's change cost; null for a run that did not record it. */
  cost: number | null;
  /** The layout version an approval made. */
  version: number | null;
  /** The Openings step after the rounds: a low fence approved, or the openings kept open. */
  openings?: true;
  /** The suggested rules left open when the user said No to an extra round. */
  leftOpen?: number[];
  /** The ideas the round tried that made no card; only when it kept any. */
  tried?: TriedIdea[];
  triedMore?: number;
}

/**
 * One entry per answered fix round, oldest first: the stage log says what happened (an apply that
 * made a new layout version is an approval, one that did not is a skip, a scene right after the
 * answer is a stop), the layout version names the option and its cost, and the round's question gives the kind.
 */
export function roundHistory(
  events: readonly RunEvent[],
  stages: readonly RunStage[],
  versions: readonly RunVersion[],
): RoundEntry[] {
  // A retried round asks again: the newest question of a round is the one that was answered.
  const asked = new Map<number, FixRoundQuestion>();
  const offers: { round: number; open: number[] }[] = []; // the extra-round questions, in order
  for (const event of events) {
    const question = event.event === "question" ? fixQuestion(event.data) : null;
    if (question) asked.set(question.round, question);
    if (event.event === "question" && isSuggestionsQuestion(event.data)) {
      offers.push({ round: event.data.round, open: [...new Set(event.data.open.map((o) => o.rule))] });
    }
  }
  let offered = 0;

  const entries: RoundEntry[] = [];
  stages.forEach((row, i) => {
    if (row.stage === "ask_suggestions" && row.outcome === "done") {
      const offer = offers[offered++];
      const next = stages.slice(i + 1).find((s) => s.outcome === "done");
      if (next && next.stage !== "propose_fixes") {
        const round = offer?.round ?? row.round ?? 0;
        const empty = { label: null, option: null, cost: null, version: null };
        entries.push({ round, kind: "suggestions", outcome: "left_open", leftOpen: offer?.open ?? [], ...empty });
      }
      return;
    }
    const openings = row.stage === "approve_fence";
    if ((row.stage !== "approve" && !openings) || row.outcome !== "done" || row.round === null) return;
    // A cancelled or failed row repeats the old layout version and its stage runs again.
    const next = stages.slice(i + 1).find((s) => s.outcome === "done");
    if (!next) return;
    const question = openings ? undefined : asked.get(row.round);
    const entry = {
      round: row.round,
      kind: question?.round_kind ?? null,
      ...(openings && { openings: true as const }),
      ...(!!question?.tried?.length && { tried: question.tried, triedMore: question.tried_more ?? 0 }),
    };
    if (next.stage === "scene") {
      const outcome = openings ? "skipped" : "stopped";
      entries.push({ ...entry, outcome, label: null, option: null, cost: null, version: null });
    } else if (next.stage === "apply" || next.stage === "apply_fence") {
      const made =
        next.layout_version !== null && next.layout_version !== row.layout_version
          ? versions.find((v) => v.version === next.layout_version)
          : undefined;
      if (!made) {
        entries.push({ ...entry, outcome: "skipped", label: null, option: null, cost: null, version: null });
        return;
      }
      entries.push({
        ...entry,
        outcome: "approved",
        label: made.note,
        option: made.option ?? null,
        cost: typeof made.cost === "number" ? made.cost : null,
        version: made.version,
      });
    }
    // anything else is a retry: the round runs again and its answer comes later
  });
  return entries;
}

function fixQuestion(question: Parameters<typeof isFixRoundQuestion>[0]): FixRoundQuestion | null {
  return isFixRoundQuestion(question) ? question : null;
}
