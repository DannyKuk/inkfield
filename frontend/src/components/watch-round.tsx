"use client";

import { Play } from "lucide-react";
import dynamic from "next/dynamic";
import { useCallback, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { currentPlaytest } from "@/lib/map-2d";
import type { RunResults } from "@/lib/use-run-results";
import { useWebgl } from "@/lib/webgl";

// three.js needs the browser, and a round is watched only on request.
const WatchPlayer = dynamic(() => import("@/components/watch-player"), { ssr: false });

/** The entry in the Playtest panel: watch one recorded round on the ink model. */
export function WatchRound({ runId, results, interrupt }: { runId: string; results: RunResults; interrupt?: unknown }) {
  // Opened under one question; a dialog that asks something opens outside the fullscreen view, so a new one closes it.
  const [openFor, setOpenFor] = useState<{ interrupt: unknown } | null>(null);
  const open = !!openFor && openFor.interrupt === interrupt;
  const entry = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpenFor(null), []);
  const webgl = useWebgl();
  const layout = results.layout.data;
  const played = layout ? currentPlaytest(results.playtest.data, layout.versions)?.layout_version : undefined;
  const current = played !== undefined;

  let note: string | null = null;
  if (!webgl) note = "This browser can't draw the 3D view, so a round can't be watched here.";
  else if (!current) note = "The map has changed since the bots played it. Watch a round once they have played the new one.";

  return (
    <div className="flex flex-col gap-1.5 border-t border-dashed pt-2.5">
      <p className="text-sm">See the bots play one round on the 3D model.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button ref={entry} size="sm" disabled={!!note} onClick={() => setOpenFor({ interrupt })}>
          <Play data-icon="inline-start" />
          Watch a round
        </Button>
        {note && <span className="text-xs text-muted-foreground">{note}</span>}
      </div>
      {open && layout && played !== undefined && <WatchPlayer runId={runId} layout={layout.layout} layoutVersion={played} killZones={results.playtest.data?.kill_zones ?? null} returnFocus={entry} onClose={close} />}
    </div>
  );
}
