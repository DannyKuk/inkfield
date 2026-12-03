"use client";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { FixRoundKind, RunEvent } from "@/lib/api";
import { allFenced, FENCE_ALL, type RoundEntry } from "@/lib/round-history";
import { useRoundHistory } from "@/lib/use-round-history";

const KIND: Record<FixRoundKind, string> = {
  spawns: "Spawns",
  objective: "Objective",
  obstacles: "Obstacles",
  structure: "Structure",
};

const cost = (n: number) => String(Number(n.toFixed(2)));

function Entry({ entry }: { entry: RoundEntry }) {
  const all = entry.openings && entry.outcome === "approved" && entry.option === FENCE_ALL;
  return (
    <li data-round={entry.round} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border p-2 text-sm">
      <span className="font-medium">
        {entry.openings ? (all ? `Openings: ${allFenced(entry.label)}` : "Openings") : `Round ${entry.round}`}
        {entry.kind && `: ${KIND[entry.kind]}`}
      </span>
      {entry.outcome === "approved" ? (
        <>
          {!all && <span>{entry.label}</span>}
          <Badge variant="secondary">{entry.cost === null ? "cost unknown" : `cost ${cost(entry.cost)}`}</Badge>
        </>
      ) : (
        <>
          <span className="text-muted-foreground">
            {entry.openings ? "Kept open" : entry.outcome === "skipped" ? "Skipped" : "Stopped fixing"}
          </span>
          <Badge variant="outline">no change</Badge>
        </>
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
    <section aria-label="Round history">
      <Card size="sm">
        <CardHeader>
          <CardTitle>Round history</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          {entries.length > 0 && (
            <ol aria-label="Rounds so far" className="flex flex-col gap-1.5">
              {entries.map((entry, i) => (
                <Entry key={`${entry.round}.${i}`} entry={entry} />
              ))}
            </ol>
          )}
          {failed && (
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground" role="status">
              The history couldn&apos;t be loaded.
              <Button variant="outline" size="sm" onClick={retry}>
                Try again
              </Button>
            </p>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
