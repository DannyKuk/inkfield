"use client";

import { useEffect, useReducer, useRef, useState, type ReactNode } from "react";
import { CheckIcon, CircleAlertIcon, CircleHelpIcon, InfoIcon, Loader2 } from "lucide-react";
import { ChangeMap } from "@/components/change-map";
import { FairnessBar } from "@/components/fairness-bar";
import { Sheet } from "@/components/sheet";
import { StopFixingDialog } from "@/components/stop-fixing-dialog";
import { TriedIdeas } from "@/components/tried-ideas";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { NO_CARD, pointAt, previewOf, type CardEvent, type ModelPreview } from "@/lib/card-preview";
import { createApi, type FixOption, type FixRoundQuestion, type OpeningsQuestion, type SideResult, type TodayPlay } from "@/lib/api";
import {
  borderlineTip,
  fairCard,
  likelyTip,
  botsShare,
  cardLanes,
  costText,
  COST_TIP,
  killsText,
  laneCaptions,
  overBoth,
  roundTitle,
  walkEffect,
  ruleInfo,
  ruleNames,
  ruleTip,
  type RuleInfo,
} from "@/lib/fix-round";
import { FENCE_ALL } from "@/lib/round-history";
import { cn } from "@/lib/utils";

interface FixRoundCardsProps {
  /** A fix round, or the Openings step after the rounds: the same cards, no Stop. */
  question: FixRoundQuestion | OpeningsQuestion;
  /** The run, to look up rule names; without it the tips say just "Rule 5". */
  runId?: string;
  sending: boolean;
  failed: boolean;
  onAnswer: (answer: string) => void;
  /** Called with the card the pointer or focus is on (its After layout), or null to show the map as it is. */
  onPreview?: (preview: ModelPreview | null) => void;
  /** Adds a button that hides the dialog the cards are in, to see the map. */
  onHide?: () => void;
  /** Adds a Show on map button to each card: hides the dialog and keeps that card's After on the model. */
  onShowOnMap?: (preview: ModelPreview, index: number) => void;
  /** The id the sheet's title gets, so the dialog around it is named by it. */
  titleId?: string;
}

// Columns follow the option count; one to two cards are capped and centred, three share the width.
// A lone card on a short window is wider: its map sits beside its text.
const COLUMNS = {
  1: "md:grid-cols-[minmax(0,24rem)] md:justify-center md:short:grid-cols-[minmax(0,60rem)]",
  2: "md:grid-cols-[repeat(2,minmax(0,24rem))] md:justify-center",
  3: "md:grid-cols-3",
  4: "md:grid-cols-[repeat(2,minmax(0,24rem))] md:justify-center",
} as const;

interface Rules {
  names: ReadonlyMap<number, string>;
  info: ReadonlyMap<number, RuleInfo>;
  /** The check's results, for the rule 8 line of a question that carries no lines. */
  all: Parameters<typeof cardLanes>[2];
}

// Rule names come from the run's rule check; one fetch, and the tips fall back to the id alone.
function useRules(runId: string | undefined): Rules {
  const [rules, setRules] = useState<Rules>(() => ({ names: ruleNames(null), info: ruleInfo(null), all: null }));
  useEffect(() => {
    if (!runId) return;
    let current = true;
    createApi()
      .getCheck(runId)
      .then(
        (check) => current && setRules({ names: ruleNames(check.rules), info: ruleInfo(check.rules), all: check.rules }),
        () => {},
      );
    return () => {
      current = false;
    };
  }, [runId]);
  return rules;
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
      // Walking the model keeps its keys (S is walk back).
      if (document.pointerLockElement) return;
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
      className="hidden rounded-sm border border-current/40 px-1 font-mono text-[0.6875rem] leading-4 opacity-80 sm:inline"
    >
      {children}
    </kbd>
  );
}

/** The fix-round question as a sheet of cards, one per option; approving sends the option's id. */
export function FixRoundCards({
  question,
  runId,
  sending,
  failed,
  onAnswer,
  onPreview,
  onHide,
  onShowOnMap,
  titleId,
}: FixRoundCardsProps) {
  const rules = useRules(runId);
  const [selected, setSelected] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const approveButtons = useRef(new Map<string, HTMLButtonElement>());
  const options = question.options;
  const problem = question.problem ? PROBLEMS[question.problem] : null;
  const cards = !problem && options.length > 0;
  const openings = question.kind === "openings";
  // An extra round with no card leaves the map as it is: going on is all there is to do.
  const extraDone = question.kind === "fix_round" && question.round_kind === "suggestions" && question.problem === "no_safe_change";
  const skipText = openings ? "Keep the openings open" : extraDone ? "Continue" : "Skip this round";
  const title = openings
    ? "Openings: close the map's edge with low fences?"
    : roundTitle(question.round, question.rounds, question.round_kind);

  const [pointer, point] = useReducer(pointAt, NO_CARD);
  const preview = cards ? previewOf(pointer, options) : null;
  const previewKey = preview?.id ?? null;
  const latestPreview = useRef(onPreview);
  useEffect(() => {
    latestPreview.current = onPreview;
  });
  useEffect(() => {
    latestPreview.current?.(preview);
    // Only a change of card is news; the same card's preview is not sent again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewKey]);
  useEffect(() => () => latestPreview.current?.(null), []);
  // A send disables Approve, and a disabled button may never blur: forget the focused card.
  useEffect(() => {
    if (sending) point({ type: "drop_focus" });
  }, [sending]);

  useRoundKeys({
    count: cards ? options.length : 0,
    paused: sending || confirming,
    onPick: (index) => {
      setSelected(options[index].id);
      approveButtons.current.get(options[index].id)?.focus();
    },
    onSkip: () => onAnswer(question.skip),
  });

  return (
    <TooltipProvider>
      <Sheet
        title={title}
        meta={problem ? "the map stays as it was" : `${options.length} ${options.length === 1 ? "option" : "options"}`}
        actions={
          onHide && (
            <Button variant="outline" size="sm" aria-keyshortcuts="Escape" onClick={onHide}>
              Hide to see the map
              <Key>Esc</Key>
            </Button>
          )
        }
        pinned
        titleId={titleId}
        className="w-full"
      >
        <div className="flex flex-col gap-3 p-3.5">
          <FailingRules ids={question.failing} rules={rules} bots={botsShare(question.today)} />
          {openings && (
            <p className="text-sm text-muted-foreground">
              An opening stays open unless you approve its fence. Players still see out over it.
            </p>
          )}
          {question.escalation && (
            <Alert>
              <InfoIcon aria-hidden />
              <AlertDescription>
                {question.escalation}
                {"escalation_details" in question && question.escalation_details && question.escalation_details !== question.escalation && (
                  <details className="mt-1">
                    <summary className="cursor-pointer text-xs underline-offset-2 hover:underline">Details</summary>
                    <p className="mt-1">{question.escalation_details}</p>
                  </details>
                )}
              </AlertDescription>
            </Alert>
          )}
          {problem ? (
            <Alert variant={question.problem === "failed" ? "destructive" : "default"}>
              <CircleAlertIcon aria-hidden />
              <AlertTitle>{question.question || problem.title}</AlertTitle>
              <AlertDescription>{("sample" in question && question.sample) || (extraDone ? "The map stays as it is." : problem.text)}</AlertDescription>
            </Alert>
          ) : cards ? (
            <ul
              data-columns={Math.min(options.length, 4)}
              className={`grid items-stretch gap-3 ${COLUMNS[Math.min(options.length, 4) as 1 | 2 | 3 | 4]}`}
            >
              {options.map((option, i) => (
                <li key={option.id} className="flex min-w-0">
                  <OptionCard
                    option={option}
                    alone={options.length === 1}
                    index={i + 1}
                    rules={rules}
                    lanes={question.lanes}
                    today={question.today ?? null}
                    sending={sending}
                    selected={selected === option.id}
                    approveRef={(el) => {
                      if (el) approveButtons.current.set(option.id, el);
                      else approveButtons.current.delete(option.id);
                    }}
                    onBlur={() => setSelected((now) => (now === option.id ? null : now))}
                    onPoint={point}
                    onApprove={() => onAnswer(option.id)}
                    onShowOnMap={
                      onShowOnMap && (() => onShowOnMap({ id: option.id, label: option.label, layout: option.after, before: option.before, actions: option.actions }, i + 1))
                    }
                  />
                </li>
              ))}
            </ul>
          ) : (
            <Alert>
              <AlertDescription>{question.question}</AlertDescription>
            </Alert>
          )}
          {"tried" in question && <TriedIdeas tried={question.tried} more={question.tried_more} />}
          <SendError failed={failed} />
          {cards && (
            <p className="hidden text-xs text-muted-foreground sm:block">
              Keys: {options.length > 1 ? `1-${options.length}` : "1"} to pick an option, Enter to approve it, S to{" "}
              {openings ? "keep the openings open" : "skip this round"}.
            </p>
          )}
        </div>
        <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 border-t bg-card px-3.5 py-2.5">
          <p className="text-sm text-muted-foreground">
            {cards ? "Nothing on your map changes until you approve." : "Your map stays as it is."}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            {question.retry && (
              <Button disabled={sending} onClick={() => onAnswer(question.retry as string)}>
                Try again
              </Button>
            )}
            <Button variant="outline" aria-keyshortcuts="S" disabled={sending} onClick={() => onAnswer(question.skip)}>
              {skipText}
              <Key>S</Key>
            </Button>
            {!problem && question.stop && (
              <Button variant="outline" disabled={sending} onClick={() => setConfirming(true)}>
                Stop fixing
              </Button>
            )}
          </div>
        </div>
      </Sheet>

      <StopFixingDialog
        open={confirming}
        onOpenChange={setConfirming}
        onConfirm={() => {
          setConfirming(false);
          if (question.stop) onAnswer(question.stop);
        }}
      />
    </TooltipProvider>
  );
}

// A rule as a chip with its words on hover; `look` is the colour it reads in.
const LOOKS = {
  must: "border-destructive text-foreground",
  suggest: "border-dashed border-should text-foreground",
  ok: "border-ok text-foreground",
} as const;

function RuleChip({
  id,
  rules,
  look,
  note,
  borderline,
}: {
  id: number;
  rules: Rules;
  look: keyof typeof LOOKS | "kind";
  /** A short line after the name, e.g. today's bots for rule 12. */
  note?: string | null;
  /** Marks the chip borderline; this is its hover text. */
  borderline?: string | null;
}) {
  const info = rules.info.get(id);
  const name = rules.names.get(id);
  const shown = look === "kind" ? (info?.kind ?? "must") : look;
  const tip = [ruleTip(id, rules.names), info?.explanation, note, borderline]
    .filter(Boolean)
    .map((part) => part!.replace(/\.$/, ""))
    .join(". ");
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <span
            tabIndex={0}
            data-rule={id}
            className={cn(
              "inline-flex cursor-help items-center gap-1.5 border bg-card px-1.5 py-0.5 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
              LOOKS[shown],
            )}
          />
        }
      >
        {look === "ok" && <CheckIcon aria-hidden className="size-3 text-ok" />}
        {name ? (
          <>
            <b className={cn("font-mono", look !== "ok" && (shown === "suggest" ? "text-should" : "text-destructive"))}>{id}</b>{" "}
            {name}
          </>
        ) : (
          `Rule ${id}`
        )}
        {note && <span className="text-muted-foreground">{` · ${note}`}</span>}
        {borderline && <span className="font-semibold text-should">{" · borderline"}</span>}
      </TooltipTrigger>
      <TooltipContent>{tip}</TooltipContent>
    </Tooltip>
  );
}

const BOTS_RULE = 12;

// On a short window the map never takes more than about half the height, centred in its frame.
const MAP_CAP = "short:mx-auto short:w-auto short:max-w-full short:max-h-[calc(50dvh-4rem)]";

function FailingRules({ ids, rules, bots }: { ids: readonly number[]; rules: Rules; bots: string | null }) {
  if (!ids.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-muted-foreground">Still failing:</span>
      <ul aria-label="Rules that still fail" className="flex flex-wrap gap-2">
        {ids.map((id) => (
          <li key={id}>
            <RuleChip id={id} rules={rules} look="kind" note={id === BOTS_RULE ? bots : null} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function OptionCard({
  option,
  alone,
  index,
  rules,
  lanes,
  today,
  sending,
  selected,
  approveRef,
  onBlur,
  onApprove,
  onPoint,
  onShowOnMap,
}: {
  option: FixOption;
  /** The only card of the round: on a short window the map and the text sit side by side. */
  alone: boolean;
  index: number;
  rules: Rules;
  /** The question's lines; this card draws those of the rules it clears. */
  lanes: unknown;
  /** The bots on the map as it is; null when the question does not say. */
  today: TodayPlay | null;
  sending: boolean;
  selected: boolean;
  approveRef: (el: HTMLButtonElement | null) => void;
  /** The pick only stands while Enter really approves it, i.e. while Approve has focus. */
  onBlur: () => void;
  onApprove: () => void;
  /** Pointer and focus moving onto or off this card, for the 3D model's preview. */
  onPoint: (event: CardEvent) => void;
  /** Hides the dialog and keeps this card's After on the model; absent outside a dialog. */
  onShowOnMap?: () => void;
}) {
  const [view, setView] = useState<"before" | "after">("after");
  const lines = cardLanes(option, lanes, rules.all);
  const effect = walkEffect(lines);
  // Now shows the bots on the map as it is, After the card's re-test.
  const play = view === "before" ? today : option;
  return (
    <Card
      variant="plain"
      data-testid="fix-card"
      data-selected={selected}
      onMouseEnter={() => onPoint({ type: "enter", id: option.id })}
      onMouseLeave={() => onPoint({ type: "leave", id: option.id })}
      onFocus={() => onPoint({ type: "focus", id: option.id })}
      onBlur={(event) => {
        // Focus moving between the card's own buttons stays on the card.
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) onPoint({ type: "blur", id: option.id });
      }}
      className="w-full transition-[border-color,box-shadow] hover:border-foreground hover:shadow-sheet-sm data-[selected=true]:border-primary data-[selected=true]:ring-2 data-[selected=true]:ring-primary"
    >
      <CardHeader>
        <CardTitle className="flex items-start gap-2 break-words">
          <span
            aria-hidden
            className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center border border-foreground font-mono text-xs"
          >
            {index}
          </span>
          <h3 aria-label={`Option ${index}: ${option.label}`} className="min-w-0 flex-1">
            {option.label}
          </h3>
          {option.id === FENCE_ALL && <span className="hand-note shrink-0 text-sm">one click</span>}
        </CardTitle>
      </CardHeader>
      <CardContent className={cn("flex flex-1 flex-col gap-3", alone && "md:short:grid md:short:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] md:short:grid-rows-[auto_1fr] md:short:gap-x-4")}>
        {effect && (
          <p data-testid="card-effect" className={cn("text-sm font-semibold", alone && "md:short:col-start-2 md:short:row-start-1")}>
            {effect}
          </p>
        )}
        <div className={cn("contents", alone && "md:short:col-start-1 md:short:row-start-1 md:short:row-span-2 md:short:flex md:short:flex-col md:short:gap-3")}>
          <div className="flex items-center justify-between gap-2">
            <ToggleGroup
              aria-label={`Option ${index} map`}
              value={[view]}
              onValueChange={([next]) => next && setView(next as "before" | "after")}
              spacing={0}
            >
              {(["before", "after"] as const).map((v) => (
                <ToggleGroupItem
                  key={v}
                  value={v}
                  variant="outline"
                  size="sm"
                  className="aria-pressed:border-foreground aria-pressed:bg-foreground aria-pressed:text-background"
                >
                  {v === "before" ? "Now" : "After"}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            {onShowOnMap && (
              <Button variant="outline" size="sm" disabled={sending} onClick={onShowOnMap}>
                Show on map
              </Button>
            )}
          </div>
          <figure className="flex flex-col gap-1">
            <ChangeMap view={view} before={option.before} after={option.after} actions={option.actions} lanes={lines} className={MAP_CAP} />
            {laneCaptions(lines, view).map((caption) => (
              <figcaption key={caption} className="text-xs text-muted-foreground">
                {caption}
              </figcaption>
            ))}
          </figure>
        </div>
        <div className={cn("contents", alone && "md:short:col-start-2 md:short:flex md:short:flex-col md:short:gap-3")}>
          {option.reason && <p className="ink-text break-words text-base short:text-sm">{option.reason}</p>}
          <Fixes option={option} rules={rules} />
          <OverBoth today={today} option={option} />
          {play ? (
            <div className="flex flex-col gap-2" data-play={view}>
              <FairnessBar label="Team A wins" {...bar(play.normal)} />
              <FairnessBar label="Sides swapped" {...bar(play.swapped)} />
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">This question has no bot numbers for the map as it is.</p>
          )}
          <Numbers option={option} view={view} today={today} />
        </div>
      </CardContent>
      <CardFooter className="mt-auto">
        <Button ref={approveRef} onBlur={onBlur} className="w-full" aria-keyshortcuts={selected ? "Enter" : undefined} disabled={sending} onClick={onApprove}>
          {sending && <Loader2 className="animate-spin" aria-hidden />}
          Approve
          <Key>{selected ? "Enter" : index}</Key>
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

const bar = (result: SideResult) => ({
  rate: result.a_win_rate,
  interval: (result.a_win_ci95?.every((n) => typeof n === "number") ? result.a_win_ci95 : null) as [number, number] | null,
  borderline: result.borderline === true,
});

function Fixes({ option, rules }: { option: FixOption; rules: Rules }) {
  const breaks = option.breaks ?? [];
  return (
    <div className="flex flex-col gap-1.5 text-xs">
      {option.fixes.length ? (
        <RuleRow label="Fixes" aria="Rules this option fixes">
          {option.fixes.map((id) => (
            <li key={id}>
              <RuleChip id={id} rules={rules} look="ok" borderline={id === BOTS_RULE ? borderlineTip(option) : null} />
            </li>
          ))}
        </RuleRow>
      ) : (
        <p className="text-muted-foreground">Fixes no must rule.</p>
      )}
      {breaks.length > 0 && (
        <RuleRow label="Breaks" aria="Rules this option breaks">
          {breaks.map((id) => (
            <li key={id}>
              <RuleChip id={id} rules={rules} look="kind" note={rules.info.get(id)?.kind === "suggest" ? "suggestion" : id === BOTS_RULE ? "must" : rules.info.get(id)?.kind} />
            </li>
          ))}
        </RuleRow>
      )}
    </div>
  );
}

function RuleRow({ label, aria, children }: { label: string; aria: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-muted-foreground">{label}</span>
      <ul aria-label={aria} className="flex flex-wrap gap-1.5">
        {children}
      </ul>
    </div>
  );
}

function Hint({ label, text }: { label: string; text: string }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <button
            type="button"
            aria-label={label}
            className="inline-flex align-middle text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50"
          />
        }
      >
        <CircleHelpIcon aria-hidden className="size-3.5" />
      </TooltipTrigger>
      <TooltipContent>{text}</TooltipContent>
    </Tooltip>
  );
}

const KILLS_TIP = "Share of all kills within 8 m of X. Lower means X is less of a death trap.";
const OVER_BOTH_TIP =
  // not-a-prompt: hover help shown to the user
  "Spawn A's side's share of the decided bot rounds, as laid out and with the sides swapped together, counted as in the rule 12 chip. Fair is 45-55%.";

/** The one win rate over both arrangements, now and after, as the rule 12 chip counts it; nothing for an older card without it. */
function OverBoth({ today, option }: { today: TodayPlay | null; option: FixOption }) {
  if (option.spawn_a_win_rate === undefined) return null;
  const now = today ? (overBoth(today.spawn_a_win_rate) ?? "not measured") : null;
  const after = overBoth(option.spawn_a_win_rate) ?? "not measured";
  return (
    <p data-testid="over-both" className="text-sm">
      <span className="text-muted-foreground">Over both arrangements</span>{" "}
      {now && (
        <>
          <b className="tabular-nums">{now}</b> <span aria-hidden>→</span>{" "}
          <span className="sr-only">after the change</span>{" "}
        </>
      )}
      <b className="tabular-nums">{after}</b>
      {option.borderline && <BorderlineMark tip={likelyTip(option) ?? (fairCard(option) ? borderlineTip(option) : null) ?? BORDERLINE_TIP} />}{" "}
      <Hint label="About the win rate over both arrangements" text={OVER_BOTH_TIP} />
    </p>
  );
}

// not-a-prompt: hover help shown to the user
const BORDERLINE_TIP = "Near the fair line: another bot test may say the opposite";

function BorderlineMark({ tip }: { tip: string }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <span
            tabIndex={0}
            data-testid="over-both-borderline"
            className="cursor-help font-semibold text-should outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
          />
        }
      >
        {" · borderline"}
      </TooltipTrigger>
      <TooltipContent>{tip}</TooltipContent>
    </Tooltip>
  );
}

function Numbers({ option, view, today }: { option: FixOption; view: "before" | "after"; today: TodayPlay | null }) {
  const now = view === "before";
  const killsToday = today ? today.kills_near_x : undefined;
  const kills = now ? killsToday : option.kills_near_x;
  const killsTip = killsToday === undefined ? KILLS_TIP : `${KILLS_TIP} Today: ${killsText(killsToday)}.`;
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <p className="flex flex-wrap gap-x-4 gap-y-1">
        <span className="inline-flex items-center gap-1">
          <span className="text-muted-foreground">Kills near X</span>
          <b className="tabular-nums">{kills === undefined ? "not sent" : killsText(kills)}</b>
          <Hint label="About kills near X" text={killsTip} />
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="text-muted-foreground">Change cost</span>
          <b className="tabular-nums">{costText(option.cost)}</b>
          <Hint label="About the change cost" text={COST_TIP} />
        </span>
      </p>
      {!now && option.capped && (
        <p data-testid="capped-note" className="text-xs text-muted-foreground">
          {option.rounds_played
            ? `Tested on only ${option.rounds_played} rounds per side: the rounds ran long, so the bot test stopped early.`
            : "Tested on fewer rounds: the rounds ran long, so the bot test stopped early."}
        </p>
      )}
    </div>
  );
}
