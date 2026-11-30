"use client";

import { RuleList } from "@/components/rule-list";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { LiveCheck } from "@/lib/use-live-check";

/** The editor's side panel: the rule results of the map as drawn, and a line for the bots. */
export function EditorRules({ live, onRetry }: { live: LiveCheck; onRetry: () => void }) {
  const shown = live.state === "done" ? live.check : live.state === "missing" ? null : live.last;
  const waiting = live.state === "checking";
  return (
    <aside aria-label="Rules" className="flex flex-col gap-3">
      {live.state === "missing" && <p className="text-sm text-muted-foreground">Place A, B and X to check the rules</p>}
      {live.state === "failed" && (
        <Alert variant="destructive">
          <AlertTitle>Rule check failed</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>The rules could not be checked.</span>
            <Button variant="outline" size="sm" onClick={onRetry}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {shown && (
        <div aria-busy={waiting} className={waiting || live.state === "failed" ? "opacity-60" : undefined}>
          <RuleList check={shown} />
        </div>
      )}
      {waiting && !shown && (
        <p className="text-sm text-muted-foreground">
          Checking rules…
        </p>
      )}
      <p className="text-sm text-muted-foreground">Bots: not run yet</p>
    </aside>
  );
}
