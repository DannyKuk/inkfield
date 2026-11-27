"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { ChangeMap } from "@/components/change-map";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { createApi, type FixOption, type FixRoundQuestion, type SideResult } from "@/lib/api";
import { costText, killsText, ROUND_NAMES, ruleNames, ruleTip, stillFailing } from "@/lib/fix-round";
import { rateText } from "@/lib/map-2d";

interface FixRoundCardsProps {
  question: FixRoundQuestion;
  /** The run, to look up rule names; without it the tooltips say just "Rule 5". */
  runId?: string;
  sending: boolean;
  failed: boolean;
  onAnswer: (answer: string) => void;
}

const COLUMNS = { 1: "md:grid-cols-1", 2: "md:grid-cols-2", 3: "md:grid-cols-3" } as const;

// Rule names come from the run's rule check; one fetch, and the tips fall back to the id alone.
function useRuleNames(runId: string | undefined) {
  const [names, setNames] = useState(() => ruleNames(null));
  useEffect(() => {
    if (!runId) return;
    let current = true;
    createApi()
      .getCheck(runId)
      .then(
        (check) => current && setNames(ruleNames(check.rules)),
        () => {},
      );
    return () => {
      current = false;
    };
  }, [runId]);
  return names;
}

/** The fix-round question as cards, one per option; approving sends the option's id. */
export function FixRoundCards({ question, runId, sending, failed, onAnswer }: FixRoundCardsProps) {
  const names = useRuleNames(runId);
  const [enlarged, setEnlarged] = useState<string | null>(null);
  const options = question.options;
  const open = options.find((o) => o.id === enlarged) ?? null;
  const failing = stillFailing(question.failing);

  return (
    <TooltipProvider>
      <DialogHeader>
        <DialogTitle>
          Fix round {question.round} of {question.rounds}: {ROUND_NAMES[question.round_kind] ?? question.round_kind}
        </DialogTitle>
        <DialogDescription>
          {failing ? `${failing}. ` : ""}
          Nothing changes until you approve an option.
        </DialogDescription>
      </DialogHeader>
      {question.escalation && (
        <Alert>
          <AlertDescription>{question.escalation}</AlertDescription>
        </Alert>
      )}
      {options.length ? (
        <ul className={`grid gap-3 ${COLUMNS[Math.min(options.length, 3) as 1 | 2 | 3]}`}>
          {options.map((option, i) => (
            <li key={option.id} className="flex min-w-0">
              <OptionCard
                option={option}
                index={i + 1}
                names={names}
                sending={sending}
                onEnlarge={() => setEnlarged(option.id)}
                onApprove={() => onAnswer(option.id)}
              />
            </li>
          ))}
        </ul>
      ) : (
        <Alert>
          <AlertDescription>{question.question}</AlertDescription>
        </Alert>
      )}
      <SendError failed={failed} />
      <DialogFooter className="sm:justify-center">
        {question.retry && (
          <Button variant="outline" disabled={sending} onClick={() => onAnswer(question.retry as string)}>
            Try again
          </Button>
        )}
        <Button variant="outline" disabled={sending} onClick={() => onAnswer(question.skip)}>
          Skip this round
        </Button>
        <Button variant="ghost" disabled={sending} onClick={() => onAnswer(question.stop)}>
          Stop fixing
        </Button>
      </DialogFooter>

      <Dialog open={open !== null} onOpenChange={(next) => !next && setEnlarged(null)}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
          {open && (
            <>
              <DialogHeader>
                <DialogTitle className="break-words">{open.label}</DialogTitle>
                <DialogDescription className="break-words">{open.reason}</DialogDescription>
              </DialogHeader>
              <Maps option={open} size="large" />
              <Numbers option={open} names={names} />
              <SendError failed={failed} />
              <DialogFooter>
                <Button disabled={sending} onClick={() => onAnswer(open.id)}>
                  {sending && <Loader2 className="animate-spin" aria-hidden />}
                  Approve
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </TooltipProvider>
  );
}

function OptionCard({
  option,
  index,
  names,
  sending,
  onEnlarge,
  onApprove,
}: {
  option: FixOption;
  index: number;
  names: ReadonlyMap<number, string>;
  sending: boolean;
  onEnlarge: () => void;
  onApprove: () => void;
}) {
  return (
    <Card
      data-testid="fix-card"
      className="w-full cursor-pointer transition-shadow hover:ring-foreground/30"
      // A click anywhere on the card enlarges it, except on its own buttons and tips.
      onClick={(event) => {
        if (!(event.target as HTMLElement).closest("button, [data-no-enlarge]")) onEnlarge();
      }}
    >
      <CardHeader>
        <CardTitle className="break-words">
          Option {index}: {option.label}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-3">
        <button
          type="button"
          aria-label={`Enlarge option ${index}`}
          onClick={onEnlarge}
          className="rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          <Maps option={option} size="small" />
        </button>
        <Numbers option={option} names={names} />
        <p className="break-words text-muted-foreground">{option.reason}</p>
      </CardContent>
      <CardFooter className="mt-auto">
        <Button className="w-full" disabled={sending} onClick={onApprove}>
          {sending && <Loader2 className="animate-spin" aria-hidden />}
          Approve
        </Button>
      </CardFooter>
    </Card>
  );
}

function SendError({ failed }: { failed: boolean }) {
  if (!failed) return null;
  return (
    <Alert variant="destructive">
      <AlertDescription>{"Couldn't send your answer. Try again."}</AlertDescription>
    </Alert>
  );
}

function Maps({ option, size }: { option: FixOption; size: "small" | "large" }) {
  return (
    <div className={size === "large" ? "grid gap-3 sm:grid-cols-2" : "grid grid-cols-2 gap-2"}>
      {(["before", "after"] as const).map((view) => (
        <figure key={view} className="flex flex-col gap-1">
          <ChangeMap view={view} before={option.before} after={option.after} />
          <figcaption className="text-xs text-muted-foreground">{view === "before" ? "Now" : "After"}</figcaption>
        </figure>
      ))}
    </div>
  );
}

const side = (result: SideResult) => rateText(result.a_win_rate, result.a_win_ci95);

function Tip({ text, children }: { text: string; children: ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<Badge variant="outline" tabIndex={0} data-no-enlarge="" />}>{children}</TooltipTrigger>
      <TooltipContent>{text}</TooltipContent>
    </Tooltip>
  );
}

function Numbers({ option, names }: { option: FixOption; names: ReadonlyMap<number, string> }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1">
      <dt className="text-muted-foreground">Team A wins</dt>
      <dd>{side(option.normal)}</dd>
      <dt className="text-muted-foreground">Sides swapped</dt>
      <dd>{side(option.swapped)}</dd>
      <dt className="text-muted-foreground">Kills near X</dt>
      <dd>{killsText(option.kills_near_x)}</dd>
      <dt className="text-muted-foreground">Change cost</dt>
      <dd>
        <Tip text="How big the change is: moving a spawn costs least, walls most.">{costText(option.cost)}</Tip>
      </dd>
      <dt className="text-muted-foreground">Fixes</dt>
      <dd className="flex flex-wrap gap-1">
        {option.fixes.length
          ? option.fixes.map((id) => (
              <Tip key={id} text={ruleTip(id, names)}>
                Rule {id}
              </Tip>
            ))
          : "no rule"}
      </dd>
    </dl>
  );
}
