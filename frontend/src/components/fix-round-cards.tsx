"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { CircleAlertIcon, InfoIcon, Loader2 } from "lucide-react";
import { ChangeMap } from "@/components/change-map";
import { StopFixingDialog } from "@/components/stop-fixing-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { createApi, type FixOption, type FixRoundQuestion, type OpeningsQuestion, type SideResult } from "@/lib/api";
import { costText, killsText, ROUND_NAMES, ruleNames, ruleTip, stillFailing } from "@/lib/fix-round";
import { rateText } from "@/lib/map-2d";

interface FixRoundCardsProps {
  /** A fix round, or the Openings step after the rounds: the same cards, no Stop. */
  question: FixRoundQuestion | OpeningsQuestion;
  /** The run, to look up rule names; without it the tooltips say just "Rule 5". */
  runId?: string;
  sending: boolean;
  failed: boolean;
  onAnswer: (answer: string) => void;
}

const COLUMNS = { 1: "md:grid-cols-1", 2: "md:grid-cols-2", 3: "md:grid-cols-3", 4: "md:grid-cols-2" } as const;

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

const PROBLEMS = {
  failed: {
    title: "This round couldn't finish",
    text: "Something went wrong while the round ran, for example a model call failed.",
  },
  no_safe_change: {
    title: "No safe change found in this round",
    text: "Nothing this round can change makes the map better without breaking a rule.",
  },
} as const;

const TYPING = "input, textarea, select, [contenteditable='true'], [contenteditable='']";

/** The keys: 1-3 pick an option and focus its Approve, so Enter is that button's own click; S skips. */
function useRoundKeys({
  count,
  paused,
  onPick,
  onSkip,
}: {
  count: number;
  paused: boolean;
  onPick: (index: number) => void;
  onSkip: () => void;
}) {
  const latest = useRef({ count, paused, onPick, onSkip });
  useEffect(() => {
    latest.current = { count, paused, onPick, onSkip };
  });
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const { count, paused, onPick, onSkip } = latest.current;
      if (paused || event.defaultPrevented || event.repeat) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if ((event.target as HTMLElement | null)?.closest?.(TYPING)) return;
      if (event.key === "s" || event.key === "S") {
        event.preventDefault();
        onSkip();
      } else if (/^[1-9]$/.test(event.key) && Number(event.key) <= count) {
        event.preventDefault();
        onPick(Number(event.key) - 1);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
}

/** A shortcut hint; hidden from screen readers (the buttons carry aria-keyshortcuts) and on small screens. */
function Key({ children }: { children: ReactNode }) {
  return (
    <kbd
      aria-hidden
      className="hidden rounded border bg-muted px-1 font-mono text-xs text-muted-foreground sm:inline"
    >
      {children}
    </kbd>
  );
}

/** The fix-round question as cards, one per option; approving sends the option's id. */
export function FixRoundCards({ question, runId, sending, failed, onAnswer }: FixRoundCardsProps) {
  const names = useRuleNames(runId);
  const [enlarged, setEnlarged] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const approveButtons = useRef(new Map<string, HTMLButtonElement>());
  const options = question.options;
  const open = options.find((o) => o.id === enlarged) ?? null;
  const failing = stillFailing(question.failing);
  const problem = question.problem ? PROBLEMS[question.problem] : null;
  const cards = !problem && options.length > 0;
  const openings = question.kind === "openings";
  const skipText = openings ? "Keep the openings open" : "Skip this round";

  useRoundKeys({
    count: cards ? options.length : 0,
    paused: sending || enlarged !== null || confirming,
    onPick: (index) => {
      setSelected(options[index].id);
      approveButtons.current.get(options[index].id)?.focus();
    },
    onSkip: () => onAnswer(question.skip),
  });

  return (
    <TooltipProvider>
      <DialogHeader>
        <DialogTitle>
          {question.kind === "openings"
            ? "Openings: show the map's edge with a low fence?"
            : `Fix round ${question.round} of ${question.rounds}: ${ROUND_NAMES[question.round_kind] ?? question.round_kind}`}
        </DialogTitle>
        <DialogDescription>
          {failing ? `${failing}. ` : ""}
          {openings
            ? "An opening stays open unless you approve its fence. Players still see out over it."
            : cards
              ? "Nothing changes until you approve an option."
              : "The map stays as it was."}
        </DialogDescription>
      </DialogHeader>
      {question.escalation && (
        <Alert>
          <InfoIcon aria-hidden />
          <AlertDescription>{question.escalation}</AlertDescription>
        </Alert>
      )}
      {problem ? (
        <Alert variant={question.problem === "failed" ? "destructive" : "default"}>
          <CircleAlertIcon aria-hidden />
          <AlertTitle>{problem.title}</AlertTitle>
          <AlertDescription>{problem.text}</AlertDescription>
        </Alert>
      ) : cards ? (
        <ul className={`grid gap-3 ${COLUMNS[Math.min(options.length, 4) as 1 | 2 | 3 | 4]}`}>
          {options.map((option, i) => (
            <li key={option.id} className="flex min-w-0">
              <OptionCard
                option={option}
                index={i + 1}
                names={names}
                sending={sending}
                selected={selected === option.id}
                approveRef={(el) => {
                  if (el) approveButtons.current.set(option.id, el);
                  else approveButtons.current.delete(option.id);
                }}
                onBlur={() => setSelected((now) => (now === option.id ? null : now))}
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
      {cards && (
        <p className="hidden text-center text-xs text-muted-foreground sm:block">
          Keys: {options.length > 1 ? `1-${options.length}` : "1"} to pick an option, Enter to approve it, S to{" "}
          {openings ? "keep the openings open" : "skip this round"}.
        </p>
      )}
      <DialogFooter className="sm:justify-center">
        {question.retry && (
          <Button variant="outline" disabled={sending} onClick={() => onAnswer(question.retry as string)}>
            Try again
          </Button>
        )}
        <Button variant="outline" aria-keyshortcuts="S" disabled={sending} onClick={() => onAnswer(question.skip)}>
          {skipText}
          <Key>S</Key>
        </Button>
        {!problem && question.stop && (
          <Button variant="ghost" disabled={sending} onClick={() => setConfirming(true)}>
            Stop fixing
          </Button>
        )}
      </DialogFooter>

      <StopFixingDialog
        open={confirming}
        onOpenChange={setConfirming}
        onConfirm={() => {
          setConfirming(false);
          if (question.stop) onAnswer(question.stop);
        }}
      />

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
  selected,
  approveRef,
  onBlur,
  onEnlarge,
  onApprove,
}: {
  option: FixOption;
  index: number;
  names: ReadonlyMap<number, string>;
  sending: boolean;
  selected: boolean;
  approveRef: (el: HTMLButtonElement | null) => void;
  /** The pick only stands while Enter really approves it, i.e. while Approve has focus. */
  onBlur: () => void;
  onEnlarge: () => void;
  onApprove: () => void;
}) {
  return (
    <Card
      variant="plain"
      data-testid="fix-card"
      data-selected={selected}
      className="w-full cursor-pointer transition-[border-color,box-shadow] hover:border-foreground hover:shadow-sheet-sm data-[selected=true]:ring-2 data-[selected=true]:ring-primary"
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
        <Button ref={approveRef} onBlur={onBlur} className="w-full" aria-keyshortcuts={selected ? "Enter" : undefined} disabled={sending} onClick={onApprove}>
          {sending && <Loader2 className="animate-spin" aria-hidden />}
          Approve
          {selected && <Key>Enter</Key>}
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
      {option.capped && (
        <>
          <dt className="text-muted-foreground">Bot test</dt>
          <dd data-testid="capped-note">
            {option.rounds_played
              ? `Tested on only ${option.rounds_played} rounds per side: the rounds ran long, so the bot test stopped early.`
              : "Tested on fewer rounds: the rounds ran long, so the bot test stopped early."}
          </dd>
        </>
      )}
    </dl>
  );
}
