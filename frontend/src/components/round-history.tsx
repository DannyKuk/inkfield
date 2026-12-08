"use client";

import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/sheet";
import { TriedIdeas } from "@/components/tried-ideas";
import type { RunEvent } from "@/lib/api";
import { ROUND_NAMES, roundLabel } from "@/lib/fix-round";
import { allFenced, FENCE_ALL, rulesText, type RoundEntry } from "@/lib/round-history";
import { useRoundHistory } from "@/lib/use-round-history";

const cost = (n: number) => String(Number(n.toFixed(2)));

/** The user said No to an extra round: one line, no change. */
function LeftOpen({ entry }: { entry: RoundEntry }) {
  return (
    <li
      data-round={entry.round}
      className="grid grid-cols-[4.75rem_1fr_auto] items-baseline gap-x-3 border-b border-dashed px-3.5 py-2 text-sm last:border-b-0"
    >
      <span className="eyebrow">Suggestions</span>
      <span>Suggestions left open: {rulesText(entry.leftOpen ?? [])}</span>
      <span className="font-mono text-xs text-muted-foreground">no change</span>
    </li>
  );
}

function Entry({ entry }: { entry: RoundEntry }) {
  if (entry.outcome === "left_open") return <LeftOpen entry={entry} />;
  const all = entry.openings && entry.outcome === "approved" && entry.option === FENCE_ALL;
  const approved = entry.outcome === "approved";
  const what = entry.openings ? (all ? `Openings: ${allFenced(entry.label)}` : "Openings") : entry.kind ? ROUND_NAMES[entry.kind] : "";
  return (
    <li
      data-round={entry.round}
      className="grid grid-cols-[4.75rem_1fr_auto] items-baseline gap-x-3 border-b border-dashed px-3.5 py-2 text-sm last:border-b-0"
    >
      <span className="eyebrow">{entry.openings ? "Fences" : roundLabel(entry.round)}</span>
      <span>
        {what && <b className="font-semibold">{what}</b>}
        {approved ? (
          !all && entry.label && `${what ? ": " : ""}${entry.label}`
        ) : (
          <span className="text-muted-foreground">
            {what && ": "}
            {entry.openings ? "kept open" : entry.outcome === "skipped" ? "skipped" : "stopped fixing"}
          </span>
        )}
      </span>
      <span className="font-mono text-xs text-muted-foreground">
        {approved ? (entry.cost === null ? "cost unknown" : `cost ${cost(entry.cost)}`) : "no change"}
      </span>
      {entry.tried && (
        <div className="col-span-full mt-1">
          <TriedIdeas tried={entry.tried} more={entry.triedMore} />
        </div>
      )}
    </li>
  );
}

/** What each fix round did, oldest first; shows nothing until a round has been answered. */
export function RoundHistory({
  runId,
  events,
  baseUrl,
}: {
  runId: string;
  events: readonly RunEvent[];
  baseUrl?: string;
}) {
  const { entries, failed, retry } = useRoundHistory(runId, events, baseUrl);
  if (!entries.length && !failed) return null;
  return (
    <Sheet title="Round history">
      {entries.length > 0 && (
        <ol aria-label="Rounds so far" className="flex flex-col">
          {entries.map((entry, i) => (
            <Entry key={`${entry.round}.${i}`} entry={entry} />
          ))}
        </ol>
      )}
      {failed && (
        <p className="flex flex-wrap items-center gap-2 px-3.5 py-2.5 text-sm text-muted-foreground" role="status">
          The history couldn&apos;t be loaded.
          <Button variant="outline" size="sm" onClick={retry}>
            Try again
          </Button>
        </p>
      )}
    </Sheet>
  );
}
