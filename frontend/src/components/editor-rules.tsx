"use client";

import { RuleList } from "@/components/rule-list";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { LiveCheck } from "@/lib/use-live-check";

/** The editor's side panel: the rule results of the map as drawn, and a line for the bots. */
export function EditorRules({ live, onRetry }: { live: LiveCheck; onRetry: () => void }) {
  const shown = live.state === "done" ? live.check : live.state === "missing" ? null : live.last;
  const waiting = live.state === "checking" || live.state === "busy";
  const tooBig = live.state === "failed" ? live.tooBig : null;  return (
    <aside aria-label="Rules" className="flex flex-col gap-3">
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
                ? `${tooBig} Remove some and the rules are checked again.`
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
        <div aria-busy={waiting} className={waiting || live.state === "failed" ? "opacity-60" : undefined}>
          <RuleList check={shown} />
        </div>
      )}
      {live.state === "checking" && !shown && (
        <p className="text-sm text-muted-foreground">
          Checking rules…
        </p>
      )}
      <p className="text-sm text-muted-foreground">Bots: not run yet</p>
    </aside>
  );
}
