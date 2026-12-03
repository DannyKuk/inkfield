"use client";

import { RuleList } from "@/components/rule-list";
import { Sheet } from "@/components/sheet";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { LiveCheck } from "@/lib/use-live-check";
import { cn } from "@/lib/utils";

function metaOf(live: LiveCheck, failing: number | null) {
  if (live.state === "missing") return "waiting for A, B, X";
  if (live.state === "checking" || live.state === "busy") return "checking…";
  if (live.state === "failed") return "not checked";
  return failing ? `${failing} need work · checked live` : "all hold · checked live";
}

/** The editor's side panel: the rule results of the map as drawn, and a line for the bots. */
export function EditorRules({ live, onRetry, botsAfter }: { live: LiveCheck; onRetry: () => void; botsAfter: string }) {
  const shown = live.state === "done" ? live.check : live.state === "missing" ? null : live.last;
  const waiting = live.state === "checking" || live.state === "busy";
  const failing = shown ? shown.rules.filter((rule) => !rule.passed).length : null;
  const tooBig = live.state === "failed" ? live.tooBig : null;
  return (
    <Sheet title="Rules" meta={metaOf(live, failing)} label="Rules" className="shadow-sheet">
      <div className="flex flex-col gap-3 p-3.5">
        {live.state === "missing" && <p className="text-sm text-muted-foreground">Place A, B and X to check the rules</p>}
        {live.state === "busy" && (
          <p role="status" className="text-sm text-muted-foreground">
            The server is busy checking other maps. Trying again in a moment…
          </p>
        )}
        {live.state === "failed" && (
          <Alert variant="destructive">
            <AlertTitle>{tooBig ? "The map is too big to check" : "Rule check failed"}</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {tooBig
                  ? `${tooBig.problem} ${tooBig.fix}`
                  : live.busy
                    ? "The server is still busy. Try again in a moment."
                    : "The rules could not be checked."}
              </span>
              {!tooBig && (
                <Button variant="outline" size="sm" onClick={onRetry}>
                  Try again
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
        {shown && (
          <div
            aria-busy={waiting}
            className={cn("max-h-[26rem] overflow-y-auto [&_h3]:sr-only", (waiting || live.state === "failed") && "opacity-60")}
          >
            <RuleList check={shown} />
          </div>
        )}
        {live.state === "checking" && !shown && <p className="text-sm text-muted-foreground">Checking rules…</p>}
        <p className="border-t pt-3 text-sm text-muted-foreground">Bots: not run yet. They play after {botsAfter}.</p>
      </div>
    </Sheet>
  );
}
