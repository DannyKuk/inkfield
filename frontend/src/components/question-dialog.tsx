"use client";

import { useContext, useId, useState, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { DialogHead } from "@/components/dialog-head";
import { FixRoundCards } from "@/components/fix-round-cards";
import { SampleDataAlert } from "@/components/sample-data-marker";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { MARKERS, MarkerGlyph, WallLine } from "@/components/map-shapes";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { FixRoundQuestion, OpeningsQuestion, Question } from "@/lib/api";
import type { ModelPreview } from "@/lib/card-preview";
import { DemoChoiceContext, otherAnswerNote } from "@/lib/demo-choice";
import {
  areaOf,
  candidates,
  encodeLetterAnswer,
  encodeWallAnswer,
  imageSrc,
  letterMap,
  letterMarks,
  letterProblems,
  LETTERS,
  questionImage,
  questionKind,
  questionNote,
  skipId,
  suggestion,
  type Area,
  type Mark,
  type WallPick,
} from "@/lib/question";
import { cn } from "@/lib/utils";

interface QuestionDialogProps {
  question: Question;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Sending the answer; the buttons stay disabled until the question changes. */
  sending: boolean;
  failed: boolean;
  onAnswer: (answer: string) => void;
  /** The run, for the rule names on the fix-round cards. */
  runId?: string;
  /** The fix-round card the pointer is on, for the 3D model behind the dialog. */
  onPreview?: (preview: ModelPreview | null) => void;
  /** A round's card asks to be shown on the model: the dialog hides and the page keeps that After on the map. */
  onShowOnMap?: (preview: ModelPreview, index: number) => void;
  /** Where focus goes when a round's dialog hides, e.g. the pill's button; null leaves it to the dialog. */
  returnFocus?: React.RefObject<HTMLElement | null>;
  /** The run's fix rounds are stub ones: a red marker says the cards are not checked. */
  sampleData?: boolean;
  /** Shown above the question, e.g. the demo's step bar. */
  top?: ReactNode;
}

/** A question as a modal; it stays open until answered, Esc only hides it. The round's cards are wide, under the header. */
export function QuestionDialog({
  question,
  open, onOpenChange,
  runId,
  onPreview,
  onShowOnMap,
  returnFocus,
  sampleData,
  top,
  ...rest
}: QuestionDialogProps) {
  const titleId = useId();
  const kind = questionKind(question);
  const cards = kind === "fix_round" || kind === "openings";
  return (
    <Dialog open={open} onOpenChange={onOpenChange} disablePointerDismissal>
      <DialogContent
        showCloseButton={!cards}
        // The cards' sheet has its own title row; it names the dialog.
        aria-labelledby={cards ? titleId : undefined}
        finalFocus={cards && returnFocus ? () => returnFocus.current ?? true : undefined}
        className={cn(
          "max-h-[90vh] overflow-y-auto",
          cards ? "top-22 max-h-[calc(100dvh-7rem)] -translate-y-0 border-0 bg-transparent p-0 shadow-none sm:max-w-[min(70rem,calc(100%-2rem))]" : "sm:max-w-xl xl:max-w-2xl",
        )}
      >
        {top && <div className={cards ? undefined : "pr-7"}>{top}</div>}
        {/* The key gives each question fresh choices. */}
        {cards ? (
          <>
            <DialogDescription className="sr-only">
              Approve an option to change your map, skip this round, or hide this to see the map.
            </DialogDescription>
            {sampleData && kind === "fix_round" && <SampleDataAlert className="mb-2 bg-background" />}
            <FixRoundCards
              key={question.interrupt_id}
              question={question as FixRoundQuestion | OpeningsQuestion}
              runId={runId}
              onHide={() => onOpenChange(false)}
              onPreview={onPreview}
              onShowOnMap={onShowOnMap && ((preview, index) => {
                onShowOnMap(preview, index);
                onOpenChange(false);
              })}
              titleId={titleId}
              {...rest}
            />
          </>
        ) : kind === "letters" ? (
          <LetterForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "letter_wall" ? (
          <LetterWallForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "area" ? (
          <AreaForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "outside" ? (
          <OutsideForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "writing" ? (
          <WritingForm key={question.interrupt_id} question={question} {...rest} />
        ) : (
          <ChoiceForm key={question.interrupt_id} question={question} {...rest} />
        )}
      </DialogContent>
    </Dialog>
  );
}

type FormProps = Pick<QuestionDialogProps, "question" | "sending" | "failed" | "onAnswer">;

const READ = "Read · the run waits for you";
const CHECK = "Check · the run waits for you";

function SendError({ failed }: { failed: boolean }) {
  if (!failed) return null;
  return (
    <Alert variant="destructive">
      <AlertDescription>{"Couldn't send your answer. Try again."}</AlertDescription>
    </Alert>
  );
}

function Sending() {
  return <Loader2 className="animate-spin" aria-hidden />;
}

/** The bottom row of every question: what is still needed on the left, the skip and Send on the right. */
function AnswerBar({
  status,
  canSend,
  sending,
  onSend,
  extra,
}: {
  status: string;
  canSend: boolean;
  sending: boolean;
  onSend: () => void;
  extra?: ReactNode;
}) {
  return (
    <DialogFooter className="items-center sm:justify-between">
      <p className={cn("text-sm", canSend ? "text-ok" : "text-muted-foreground")} role="status">
        {status}
      </p>
      <div className="flex flex-wrap items-center justify-end gap-2">
        {extra}
        <Button disabled={!canSend || sending} onClick={onSend}>
          {sending && <Sending />}
          Send answer
        </Button>
      </div>
    </DialogFooter>
  );
}

// A picture with a skeleton until it has loaded.
function Crop({ src, alt, className }: { src: string; alt: string; className?: string }) {
  const [loaded, setLoaded] = useState(false);
  if (!src) {
    return (
      <div
        className={cn(
          "flex aspect-4/3 w-full items-center justify-center border bg-muted text-xs text-muted-foreground",
          className,
        )}
      >
        No picture
      </div>
    );
  }
  return (
    <div className={cn("relative aspect-4/3 w-full overflow-hidden border bg-muted", className)}>
      {!loaded && <Skeleton className="absolute inset-0" />}
      {/* A plain img: the picture comes from the server, any size. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={imageSrc(src)}
        alt={alt}
        onLoad={() => setLoaded(true)}
        className="absolute inset-0 size-full object-contain"
      />
    </div>
  );
}

interface Choice {
  id: string;
  label: string;
  /** What picking it does, in a line. */
  text?: string;
  preview?: ReactNode;
  /** The demo's line: the saved answer, or what the full app would do. */
  note?: { saved: boolean; text: string };
}

// The demo picks the saved run's answer; another one only says what the full app would do.
function useDemoPick(choices: Choice[]): { initial: string | null; choices: Choice[]; on: boolean } {
  const demo = useContext(DemoChoiceContext);
  if (!demo) return { initial: null, choices, on: false };
  const saved = choices.find((c) => c.id === demo.prepared);
  const note = (c: Choice) =>
    c.id === demo.prepared ? { saved: true, text: "the saved run's answer" } : { saved: false, text: otherAnswerNote(saved?.label ?? demo.prepared) };
  return { initial: saved?.id ?? null, choices: choices.map((c) => ({ ...c, note: note(c) })), on: true };
}

/** Cards to pick one from: nothing is sent until Send, the same for every question. */
function ChoiceCards({
  label,
  choices,
  value,
  onChange,
  disabled,
}: {
  label: string;
  choices: Choice[];
  value: string | null;
  onChange: (id: string) => void;
  disabled: boolean;
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("grid gap-3", choices.length > 1 && "sm:grid-cols-2")}>
      {choices.map((choice) => (
        <button
          key={choice.id}
          type="button"
          role="radio"
          aria-checked={value === choice.id}
          disabled={disabled}
          onClick={() => onChange(choice.id)}
          className="flex min-w-0 flex-col gap-2 border bg-card p-3 text-left outline-none transition-[border-color,box-shadow] hover:border-foreground focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-60 aria-checked:border-primary aria-checked:ring-2 aria-checked:ring-primary"
        >
          <span className="flex items-center gap-2 font-medium">
            <span
              aria-hidden
              className={cn(
                "size-3.5 shrink-0 rounded-full border border-foreground",
                value === choice.id && "border-primary bg-primary shadow-[inset_0_0_0_2px_var(--card)]",
              )}
            />
            {choice.label}
          </span>
          {choice.preview}
          {choice.text && <span className="text-sm text-muted-foreground">{choice.text}</span>}
          {choice.note &&
            (choice.note.saved ? (
              <span className="hand-note text-sm">{choice.note.text}</span>
            ) : (
              <span className="text-xs text-muted-foreground italic">{choice.note.text}</span>
            ))}
        </button>
      ))}
    </div>
  );
}

const MARK_PICK =
  "aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground";

/** The map's walls, small, with a ring round where one mark sits. */
function MarkOnMap({
  map,
  at,
  radius,
  label,
}: {
  map: NonNullable<ReturnType<typeof letterMap>>;
  at: [number, number];
  radius: number;
  label: string;
}) {
  const [width, height] = map.size;
  const ring = Math.max(radius * 1.6, Math.max(width, height) / 14);
  return (
    <figure className="flex flex-col gap-0.5" data-testid="mark-on-map">
      <svg role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} className="h-auto w-full border bg-card">
        <g className="[&_line]:[stroke-width:1.5px] [&_line]:[vector-effect:non-scaling-stroke]">
          {map.walls.map(([a, b], i) => (
            <WallLine key={i} wall={{ a, b }} />
          ))}
        </g>
        <circle cx={at[0]} cy={at[1]} r={ring} className="fill-primary/20 stroke-primary" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        <circle cx={at[0]} cy={at[1]} r={Math.max(radius * 0.5, ring / 5)} className="fill-primary" />
      </svg>
      <figcaption className="text-center text-xs text-muted-foreground">on the map</figcaption>
    </figure>
  );
}

function LetterForm({ question, sending, failed, onAnswer }: FormProps) {
  const found = candidates(question);
  const map = letterMap(question);
  const [marks, setMarks] = useState<Record<string, Mark | undefined>>(() =>
    Object.fromEntries(found.map((c) => [c.id, c.read ?? undefined])),
  );
  const { missing, extra } = letterProblems(marks);
  const unchosen = found.some((c) => !marks[c.id]);
  const tooFew = found.length < LETTERS.length;
  const ready = !tooFew && !missing.length && !extra.length && !unchosen;
  const status = tooFew
    ? "Fewer than three marks were found, so A, B and X can't all be set."
    : missing.length
      ? `Still missing: ${missing.join(", ")}`
      : extra.length
        ? `More than one: ${extra.join(", ")}`
        : unchosen
          ? "Pick one for every mark"
          : "Ready to send";
  const stop = skipId(question);

  return (
    <>
      <DialogHead
        eyebrow={READ}
        title="Which mark is which?"
        description="We need exactly one A, one B and one X. Pick a letter for each mark, then send."
      />
      <ul className="flex flex-col gap-3">
        {found.map((c, i) => (
          <li key={c.id} className={cn("grid items-center gap-3", map ? "grid-cols-[11rem_1fr_7rem] xl:grid-cols-[13rem_1fr_8rem]" : "grid-cols-[11rem_1fr] xl:grid-cols-[13rem_1fr]")}>
            <Crop src={c.contextImage || c.image} alt={`Mark ${i + 1} cut from your sketch`} />
            <div className="flex flex-col items-start gap-2">
              <ToggleGroup
                aria-label={`Mark ${i + 1}`}
                value={marks[c.id] ? [marks[c.id] as Mark] : []}
                onValueChange={([next]) => next && setMarks({ ...marks, [c.id]: next as Mark })}
                disabled={sending}
                spacing={0}
                className="flex-wrap"
              >
                {[...LETTERS, "other" as const].map((letter) => (
                  <ToggleGroupItem key={letter} value={letter} variant="outline" className={MARK_PICK}>
                    {letter === "other" ? "Other" : letter}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              {c.read && (
                <span className="text-xs text-muted-foreground">
                  we read: <b className="text-foreground">{c.read === "other" ? "Other" : c.read}</b>
                  {marks[c.id] !== c.read && <span className="hand-note ml-1.5 text-sm">you changed it</span>}
                </span>
              )}
              {c.lost && (
                <p className="text-xs text-muted-foreground">
                  Other leaves this small drawing out of the map.
                </p>
              )}
            </div>
            {map && c.at && (
              <MarkOnMap map={map} at={c.at} radius={c.radius} label={`Where mark ${i + 1} is on the map`} />
            )}
          </li>
        ))}
      </ul>
      <SendError failed={failed} />
      <AnswerBar
        status={status}
        canSend={ready}
        sending={sending}
        onSend={() => onAnswer(encodeLetterAnswer(marks))}
        extra={
          stop && (
            <Button variant="outline" disabled={sending} onClick={() => onAnswer(stop)}>
              None of these are right
            </Button>
          )
        }
      />
      {stop && (
        <p className="text-xs text-muted-foreground">
          If none of these are right, the run stops and you start a new map.
        </p>
      )}
    </>
  );
}

const WALL_PICKS: { value: WallPick; label: string }[] = [
  { value: "letter", label: "Just the letter" },
  { value: "keep", label: "Keep the wall" },
];

const EXAMPLES: { pick: WallPick; title: string; text: string }[] = [
  {
    pick: "letter",
    title: "Just the letter",
    text: "The line is a stroke of the B. It goes; the marker stays.",
  },
  {
    pick: "keep",
    title: "Keep the wall",
    text: "A wall runs out on both sides. The wall stays with the marker on it; you can tidy it in the editor.",
  },
];

// Two drawings on paper: a line that is part of the letter, and a wall the letter was written on.
function Example({ pick }: { pick: WallPick }) {
  return (
    <svg viewBox="0 0 160 80" role="img" aria-label={pick === "keep" ? "A wall under the letter" : "A line that is part of the letter"} className="w-full border bg-card">
      {pick === "keep" ? (
        <>
          <line x1="8" y1="42" x2="152" y2="42" className="stroke-foreground" strokeWidth="4" strokeLinecap="round" />
          <text x="80" y="42" textAnchor="middle" dominantBaseline="central" fontSize="34" fontWeight="700" className="fill-foreground font-hand">
            A
          </text>
        </>
      ) : (
        <>
          <line x1="69" y1="25" x2="69" y2="59" className="stroke-foreground" strokeWidth="4" strokeLinecap="round" />
          <text x="87" y="42" textAnchor="middle" dominantBaseline="central" fontSize="30" fontWeight="700" className="fill-foreground font-hand">
            B
          </text>
        </>
      )}
      <rect x="62" y="20" width="40" height="44" fill="none" className="stroke-primary" strokeWidth="1.5" strokeDasharray="4 3" />
    </svg>
  );
}

// What the map gets for a pick: the marker alone, or the marker on the wall.
function MapGets({ pick, letter }: { pick: WallPick; letter: string }) {
  const marker = MARKERS.find((m) => m.label === letter.trim().toUpperCase()) ?? MARKERS[0];
  return (
    <figure className="flex flex-col items-center gap-0.5">
      <svg viewBox="0 0 60 36" role="img" aria-label={pick === "keep" ? "The map gets a wall with the marker on it" : "The map gets the marker alone"} className="w-16 border bg-card xl:w-28">
        {pick === "keep" && <line x1="4" y1="18" x2="56" y2="18" className="stroke-foreground" strokeWidth="2.5" strokeLinecap="round" />}
        <MarkerGlyph marker={marker} at={[30, 18]} radius={8} />
      </svg>
      <figcaption className="text-[0.6875rem] text-muted-foreground">map gets</figcaption>
    </figure>
  );
}

// The demo's saved picks per letter mark; null outside the demo or for an answer that doesn't parse.
function useSavedPicks(marks: { id: string }[]): Record<string, WallPick> | null {
  const demo = useContext(DemoChoiceContext);
  if (!demo) return null;
  try {
    const parsed = JSON.parse(demo.prepared) as Record<string, WallPick>;
    return marks.every((m) => parsed[m.id] === "letter" || parsed[m.id] === "keep") ? parsed : null;
  } catch {
    return null;
  }
}

// "Just the letter" when every mark got it, else each letter's pick.
function wallPicksText(marks: { id: string; letter: string }[], picks: Record<string, WallPick>): string {
  const label = (pick: WallPick) => WALL_PICKS.find((p) => p.value === pick)?.label ?? pick;
  const all = new Set(marks.map((m) => picks[m.id]));
  if (all.size === 1) return label([...all][0]);
  return marks.map((m) => `${m.letter}: ${label(picks[m.id])}`).join(", ");
}

// Does a wall touch a letter? Keeping it leaves the mark's lines on the map.
function LetterWallForm({ question, sending, failed, onAnswer }: FormProps) {
  const marks = letterMarks(question);
  const saved = useSavedPicks(marks);
  const demo = { on: saved !== null };
  const [picks, setPicks] = useState<Record<string, WallPick>>(
    () => saved ?? Object.fromEntries(marks.map((m) => [m.id, m.skipKeeps ? "keep" : "letter"])),
  );
  const changed = saved !== null && marks.some((m) => picks[m.id] !== saved[m.id]);
  const stop = skipId(question);
  return (
    <>
      <DialogHead
        eyebrow={READ}
        title={question.question || "Does a wall touch any of these letters?"}
        description="Some lines touch a letter. Tell us if a line is only part of the letter, or a wall the letter was written on."
      />
      <ul className="grid gap-3 sm:grid-cols-2">
        {EXAMPLES.map((example) => (
          <li key={example.pick} className="flex flex-col gap-1.5 border border-dashed bg-muted/50 p-2.5">
            <span className="eyebrow">Example</span>
            <Example pick={example.pick} />
            <b className="text-sm">{example.title}</b>
            <span className="text-xs text-muted-foreground">{example.text}</span>
          </li>
        ))}
      </ul>
      <ul className="flex flex-col gap-3">
        {marks.map((m) => (
          <li key={m.id} className="grid grid-cols-[11rem_1fr_auto] items-center gap-3 xl:grid-cols-[13rem_1fr_auto]">
            <Crop src={m.contextImage || m.image} alt={`The ${m.letter} and the sketch round it`} />
            <div className="flex flex-col items-start gap-2">
              <span className="font-heading text-sm font-semibold">The {m.letter}</span>
              <ToggleGroup
                aria-label={`Letter ${m.letter}`}
                value={[picks[m.id]]}
                onValueChange={([next]) => next && setPicks({ ...picks, [m.id]: next as WallPick })}
                disabled={sending}
                spacing={0}
                className="flex-wrap"
              >
                {WALL_PICKS.map((pick) => (
                  <ToggleGroupItem key={pick.value} value={pick.value} variant="outline" className={MARK_PICK}>
                    {pick.label}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
            </div>
            <MapGets pick={picks[m.id]} letter={m.letter} />
          </li>
        ))}
      </ul>
      {changed && saved && (
        <p className="text-sm text-muted-foreground italic">{otherAnswerNote(wallPicksText(marks, saved))}</p>
      )}
      <SendError failed={failed} />
      <AnswerBar
        status="The boxed part is the letter we found."
        canSend
        sending={sending}
        onSend={() => onAnswer(encodeWallAnswer(picks))}
        extra={
          stop && !demo.on && (
            <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
              Skip
            </Button>
          )
        }
      />
    </>
  );
}

const PICK_ONE = "Pick one, then send.";

const AREA_TEXT: Record<string, string> = {
  room: "Walls on every side and an empty floor. It stays as drawn.",
  block: "One solid block with the same outline. Nobody walks there.",
};

function AreaForm({ question, sending, failed, onAnswer }: FormProps) {
  const image = questionImage(question);
  const area = areaOf(question);
  const lean = suggestion(question);
  const stop = skipId(question);
  const demo = useDemoPick(
    question.options.map((option) => ({
    id: option.id,
    label: option.label,
    text: AREA_TEXT[option.id],
    preview:
      area && (option.id === "room" || option.id === "block") ? (
        <AreaOutline
          area={area}
          label={`${option.label}: the area`}
          tint={option.id === "block" ? "fill-foreground/80 stroke-foreground" : "fill-muted stroke-foreground"}
          className="max-h-36"
        />
      ) : undefined,
    })),
  );
  const choices = demo.choices;
  const [pick, setPick] = useState<string | null>(demo.initial);
  return (
    <>
      <DialogHead
        eyebrow={CHECK}
        title={question.question || "Is this a room or a solid block?"}
        description="Nobody can walk into this area."
      />
      {image ? (
        <Crop src={image} alt="The area, cut from your sketch" />
      ) : area && !choices.some((c) => c.preview) ? (
        <AreaOutline area={area} />
      ) : null}
      {lean && (
        <p className="text-sm text-muted-foreground">
          We think it is a <Badge variant="secondary">{lean === "room" ? "room" : "solid block"}</Badge>
        </p>
      )}
      <ChoiceCards label="Room or solid block" choices={choices} value={pick} onChange={setPick} disabled={sending} />
      <SendError failed={failed} />
      <AnswerBar
        status={pick ? "Ready to send" : PICK_ONE}
        canSend={pick !== null}
        sending={sending}
        onSend={() => pick && onAnswer(pick)}
        extra={
          stop && !demo.on && (
            <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
              Leave it as drawn
            </Button>
          )
        }
      />
    </>
  );
}

const OUTSIDE_TEXT: Record<string, string> = {
  outside: "The tinted ground is dropped and the gaps become the map's edge. Nothing you drew changes.",
  map: "Players can walk there. The gaps stay open; the Openings step may offer fences later.",
};

// Ground behind a closed gap: outside the map, or part of it?
function OutsideForm({ question, sending, failed, onAnswer }: FormProps) {
  const area = areaOf(question);
  const stop = skipId(question);
  // The first sentence asks; what follows it is the detail.
  const [, asked, rest] = /^([^?]*\?)\s*([\s\S]*)$/.exec(question.question) ?? [];
  const title = asked || question.question || "Is the tinted ground outside the map?";
  // Each card draws what its answer does; answers that clash share one picture of the ground.
  const own = question.options.every((option) => option.id === "outside" || option.id === "map");
  const demo = useDemoPick(
    question.options.map((option) => ({
    id: option.id,
    label: option.label,
    text: own ? OUTSIDE_TEXT[option.id] : undefined,
    preview:
      area && own ? (
        <AreaOutline
          area={area}
          label={`${option.label}: the ground behind the gap`}
          tint={option.id === "outside" ? "fill-muted-foreground/25 stroke-muted-foreground" : "fill-should/30 stroke-should"}
          gaps={option.id === "map"}
          className="max-h-40"
        />
      ) : undefined,
    })),
  );
  const choices = demo.choices;
  const [pick, setPick] = useState<string | null>(demo.initial);
  return (
    <>
      <DialogHead eyebrow={READ} title={title} description={questionNote(question) ?? rest ?? undefined} />
      {area && !own && (
        <AreaOutline area={area} label="The ground behind the gap" tint="fill-should/30 stroke-should" />
      )}
      <ChoiceCards label="Is the ground outside the map" choices={choices} value={pick} onChange={setPick} disabled={sending} />
      <SendError failed={failed} />
      <AnswerBar
        status={pick ? "Ready to send" : PICK_ONE}
        canSend={pick !== null}
        sending={sending}
        onSend={() => pick && onAnswer(pick)}
        extra={
          stop && !demo.on && (
            <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
              Skip
            </Button>
          )
        }
      />
    </>
  );
}

// not-a-prompt: help text shown to the user
const WRITING_HELP = "We found a line of words inside the drawing (boxed). Nothing is read from it until you answer. Everything in a thin blue box is left off the map if you pick note.";

const WRITING_TEXT: Record<string, string> = {
  note: "Left off the map, never read as walls or letters.",
  map: "Read as drawn: the ink can become walls, covers or letters.",
};

// What an answer does to the words: greyed out as a note, or read as strokes like any drawing.
function WritingOutcome({ pick, label }: { pick: string; label: string }) {
  return (
    <svg viewBox="0 0 160 64" role="img" aria-label={label} className="w-full border bg-card">
      <path d="M8 8h144v48H8zM8 40h18" fill="none" className="stroke-foreground" strokeWidth="2.5" />
      {pick === "note" ? (
        <text x="80" y="38" fontSize="20" textAnchor="middle" className="fill-muted-foreground/60 font-hand">
          crates here
        </text>
      ) : (
        <path
          d="M36 32h8M40 28v10M50 30l5 8M60 28h8M72 32h6M82 28v10M90 30h8M102 32l4 6M112 28h8M124 30v8"
          fill="none"
          className="stroke-foreground"
          strokeWidth="2.5"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}

// A line of words on the drawing: a note to leave off the map, or part of the map.
function WritingForm({ question, sending, failed, onAnswer }: FormProps) {
  const image = questionImage(question);
  const stop = skipId(question);
  const demo = useDemoPick(
    question.options.map((option) => ({
    id: option.id,
    label: option.label,
    text: WRITING_TEXT[option.id],
    preview: WRITING_TEXT[option.id] ? (
      <WritingOutcome
        pick={option.id}
        label={option.id === "note" ? "The words greyed, left off the map" : "The words read as strokes"}
      />
    ) : undefined,
    })),
  );
  const choices = demo.choices;
  const [pick, setPick] = useState<string | null>(demo.initial);
  return (
    <>
      <DialogHead
        eyebrow={READ}
        title={question.question || "Is this writing a note, or part of the map?"}
        description={WRITING_HELP}
      />
      {image && (
        // In the flow at its own shape: a long strip, and a fixed-ratio box gets no height in a scrolling dialog.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={imageSrc(image)} alt="The line of words, boxed on your sketch, with what a note leaves out in thin blue boxes" className="max-h-60 w-full border bg-muted object-contain" />
      )}
      <ChoiceCards label="Note or part of the map" choices={choices} value={pick} onChange={setPick} disabled={sending} />
      <SendError failed={failed} />
      <AnswerBar
        status={pick ? "Ready to send" : PICK_ONE}
        canSend={pick !== null}
        sending={sending}
        onSend={() => pick && onAnswer(pick)}
        extra={
          stop && !demo.on && (
            <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
              Leave it as drawn
            </Button>
          )
        }
      />
    </>
  );
}

// Any other question: one card per option and the "none of these" answer.
function ChoiceForm({ question, sending, failed, onAnswer }: FormProps) {
  const stop = skipId(question);
  const demo = useDemoPick(question.options.map((option) => ({ id: option.id, label: option.label })));
  const choices = demo.choices;
  const [pick, setPick] = useState<string | null>(demo.initial);
  return (
    <>
      <DialogHead eyebrow={CHECK} title={question.question || "A question for you"} />
      <ChoiceCards label="Your answer" choices={choices} value={pick} onChange={setPick} disabled={sending} />
      <SendError failed={failed} />
      <AnswerBar
        status={pick ? "Ready to send" : PICK_ONE}
        canSend={pick !== null}
        sending={sending}
        onSend={() => pick && onAnswer(pick)}
        extra={
          stop && !demo.on && (
            <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
              Skip
            </Button>
          )
        }
      />
    </>
  );
}

// The area drawn from its coordinates when the server sent no picture; y points down like the layout.
// Gaps are dashed and in view; walls only give context, so they may run off the edge.
function AreaOutline({
  area,
  label = "Outline of the area",
  tint = "fill-primary/20 stroke-primary",
  gaps = true,
  className,
}: {
  area: Area;
  label?: string;
  tint?: string;
  /** Draw the dashed gaps; off for a picture of the ground once it is dropped from the map. */
  gaps?: boolean;
  className?: string;
}) {
  const others = area.others ?? [];
  const shown = [...area.polygon, ...area.gaps.flat(), ...others.flatMap((o) => o.polygon)];
  const xs = shown.map(([x]) => x);
  const ys = shown.map(([, y]) => y);
  const pad = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) * 0.15 || 1;
  const box = [
    Math.min(...xs) - pad,
    Math.min(...ys) - pad,
    Math.max(...xs) - Math.min(...xs) + 2 * pad,
    Math.max(...ys) - Math.min(...ys) + 2 * pad,
  ];
  return (
    <figure className="flex flex-col gap-1">
      <svg
        role="img"
        aria-label={label}
        viewBox={box.join(" ")}
        className={cn("max-h-60 w-full border bg-muted", className)}
      >
        <polygon
          points={area.polygon.map((p) => p.join(",")).join(" ")}
          className={tint}
          strokeWidth={box[2] / 100}
          strokeLinejoin="round"
        />
        {others.map(({ polygon, areaM2, label: size }, i) => (
          <g key={`o${i}`} data-testid="other-area">
            <polygon
              points={polygon.map((p) => p.join(",")).join(" ")}
              className="fill-none stroke-muted-foreground"
              strokeWidth={box[2] / 150}
              strokeLinejoin="round"
            />
            {(size !== undefined || areaM2 !== undefined) && (
              <text
                x={polygon.reduce((sum, p) => sum + p[0], 0) / polygon.length}
                y={polygon.reduce((sum, p) => sum + p[1], 0) / polygon.length}
                fontSize={box[2] / 18}
                textAnchor="middle"
                dominantBaseline="middle"
                className="fill-foreground stroke-muted"
                strokeWidth={box[2] / 80}
                paintOrder="stroke"
              >
                {size ?? `${Math.round(areaM2 ?? 0)} m²`}
              </text>
            )}
          </g>
        ))}
        {area.walls.map(([a, b], i) => (
          <line
            key={`w${i}`}
            data-testid="wall"
            x1={a[0]}
            y1={a[1]}
            x2={b[0]}
            y2={b[1]}
            className="stroke-foreground"
            strokeWidth={0.4}
            strokeLinecap="round"
          />
        ))}
        {gaps &&
          area.gaps.map(([a, b], i) => (
            <g key={`g${i}`} data-testid="gap" className="fill-none stroke-destructive">
              <line
                x1={a[0]}
                y1={a[1]}
                x2={b[0]}
                y2={b[1]}
                strokeWidth={box[2] / 60}
                strokeDasharray={`${box[2] / 80} ${box[2] / 120}`}
              />
              {/* A ring, so a short gap on a big map is easy to find. */}
              <circle
                cx={(a[0] + b[0]) / 2}
                cy={(a[1] + b[1]) / 2}
                r={Math.max(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2, 0) + box[2] / 30}
                strokeWidth={box[2] / 200}
              />
            </g>
          ))}
      </svg>
      {area.areaM2 !== undefined && (
        <figcaption className="text-sm text-muted-foreground">
          About {Math.round(area.areaM2)} m²
        </figcaption>
      )}
    </figure>
  );
}
