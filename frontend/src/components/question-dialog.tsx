"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FixRoundCards } from "@/components/fix-round-cards";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { FixRoundQuestion, OpeningsQuestion, Question } from "@/lib/api";
import {
  areaOf,
  candidates,
  encodeLetterAnswer,
  encodeWallAnswer,
  imageSrc,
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
}

/** The run's question as a modal; it stays open until answered, Esc only hides it. */
export function QuestionDialog({ question, open, onOpenChange, runId, ...rest }: QuestionDialogProps) {
  const kind = questionKind(question);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} disablePointerDismissal>
      <DialogContent
        showCloseButton={false}
        className={`max-h-[90vh] overflow-y-auto ${kind === "fix_round" || kind === "openings" ? "sm:max-w-5xl" : "sm:max-w-xl"}`}
      >
        {/* The key gives each question fresh choices. */}
        {kind === "fix_round" || kind === "openings" ? (
          <FixRoundCards
            key={question.interrupt_id}
            question={question as FixRoundQuestion | OpeningsQuestion}
            runId={runId}
            {...rest}
          />
        ) : kind === "letters" ? (
          <LetterForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "letter_wall" ? (
          <LetterWallForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "area" ? (
          <AreaForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "outside" ? (
          <OutsideForm key={question.interrupt_id} question={question} {...rest} />
        ) : (
          <ChoiceForm key={question.interrupt_id} question={question} {...rest} />
        )}
      </DialogContent>
    </Dialog>
  );
}

type FormProps = Pick<QuestionDialogProps, "question" | "sending" | "failed" | "onAnswer">;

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

// A picture with a skeleton until it has loaded.
function Crop({ src, alt }: { src: string; alt: string }) {
  const [loaded, setLoaded] = useState(false);
  if (!src) {
    return (
      <div className="flex aspect-4/3 w-full items-center justify-center rounded-md border bg-muted text-xs text-muted-foreground">
        No picture
      </div>
    );
  }
  return (
    <div className="relative aspect-4/3 w-full overflow-hidden rounded-md border bg-muted">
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

function LetterForm({ question, sending, failed, onAnswer }: FormProps) {
  const found = candidates(question);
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
      <DialogHeader>
        <DialogTitle>Which mark is which?</DialogTitle>
        <DialogDescription>
          We need exactly one A, one B and one X. Please check these.
        </DialogDescription>
      </DialogHeader>
      <ul className="flex flex-col gap-3">
        {found.map((c, i) => (
          <li key={c.id} className="grid grid-cols-[8rem_1fr] items-center gap-3">
            <Crop src={c.image} alt={`Mark ${i + 1} cut from your sketch`} />
            <div className="flex flex-col items-start gap-2">
              <ToggleGroup
                aria-label={`Mark ${i + 1}`}
                value={marks[c.id] ? [marks[c.id] as Mark] : []}
                onValueChange={([next]) => next && setMarks({ ...marks, [c.id]: next as Mark })}
                disabled={sending}
                className="flex-wrap"
              >
                {[...LETTERS, "other" as const].map((letter) => (
                  <ToggleGroupItem
                    key={letter}
                    value={letter}
                    variant="outline"
                    className="aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground"
                  >
                    {letter === "other" ? "Other" : letter}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              {c.read && <Badge variant="secondary">we read: {c.read === "other" ? "Other" : c.read}</Badge>}
              {c.lost && (
                <p className="text-xs text-muted-foreground">
                  Other leaves this small drawing out of the map.
                </p>
              )}
            </div>
          </li>
        ))}
      </ul>
      <SendError failed={failed} />
      <DialogFooter className="items-center sm:justify-between">
        <p className="text-sm text-muted-foreground" role="status">
          {status}
        </p>
        <Button disabled={!ready || sending} onClick={() => onAnswer(encodeLetterAnswer(marks))}>
          {sending && <Sending />}
          Send answer
        </Button>
      </DialogFooter>
      {stop && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3">
          <p className="text-xs text-muted-foreground">
            If none of these are right, the run stops and you start a new map.
          </p>
          <Button variant="ghost" size="sm" disabled={sending} onClick={() => onAnswer(stop)}>
            None of these are right
          </Button>
        </div>
      )}
    </>
  );
}

const WALL_PICKS: { value: WallPick; label: string }[] = [
  { value: "letter", label: "Just the letter" },
  { value: "keep", label: "Keep the wall" },
];

// Was a wall drawn under a letter? Keeping it leaves the mark's lines on the map.
function LetterWallForm({ question, sending, failed, onAnswer }: FormProps) {
  const marks = letterMarks(question);
  const [picks, setPicks] = useState<Record<string, WallPick>>(() =>
    Object.fromEntries(marks.map((m) => [m.id, m.skipKeeps ? "keep" : "letter"])),
  );
  const stop = skipId(question);
  return (
    <>
      <DialogHeader>
        <DialogTitle>{question.question || "Was a wall drawn under any of these letters?"}</DialogTitle>
        <DialogDescription>
          Keep the wall leaves every line of that mark on the map, with the marker on top. You can
          remove the letter&apos;s lines in the editor.
        </DialogDescription>
      </DialogHeader>
      <ul className="flex flex-col gap-3">
        {marks.map((m) => (
          <li key={m.id} className="grid grid-cols-[8rem_1fr] items-center gap-3">
            <Crop src={m.image} alt={`The ${m.letter} cut from your sketch`} />
            <div className="flex flex-col items-start gap-2">
              <span className="text-sm font-medium">{m.letter}</span>
              <ToggleGroup
                aria-label={`Letter ${m.letter}`}
                value={[picks[m.id]]}
                onValueChange={([next]) => next && setPicks({ ...picks, [m.id]: next as WallPick })}
                disabled={sending}
                className="flex-wrap"
              >
                {WALL_PICKS.map((pick) => (
                  <ToggleGroupItem
                    key={pick.value}
                    value={pick.value}
                    variant="outline"
                    className="aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground"
                  >
                    {pick.label}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
            </div>
          </li>
        ))}
      </ul>
      <SendError failed={failed} />
      <DialogFooter>
        {stop && (
          <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
            Skip
          </Button>
        )}
        <Button disabled={sending} onClick={() => onAnswer(encodeWallAnswer(picks))}>
          {sending && <Sending />}
          Send answer
        </Button>
      </DialogFooter>
    </>
  );
}

function AreaForm({ question, sending, failed, onAnswer }: FormProps) {
  const image = questionImage(question);
  const area = areaOf(question);
  const lean = suggestion(question);
  const stop = skipId(question);
  return (
    <>
      <DialogHeader>
        <DialogTitle>{question.question || "Is this a room or a solid block?"}</DialogTitle>
        <DialogDescription>Nobody can walk into this area.</DialogDescription>
      </DialogHeader>
      {image ? (
        <Crop src={image} alt="The area, cut from your sketch" />
      ) : area ? (
        <AreaOutline area={area} />
      ) : null}
      {lean && (
        <p className="text-sm text-muted-foreground">
          We think it is a <Badge variant="secondary">{lean === "room" ? "room" : "solid block"}</Badge>
        </p>
      )}
      <SendError failed={failed} />
      <DialogFooter>
        {question.options.map((option) => (
          <Button
            key={option.id}
            variant={option.id === "room" ? "outline" : "default"}
            disabled={sending}
            onClick={() => onAnswer(option.id)}
          >
            {sending && <Sending />}
            {option.label}
          </Button>
        ))}
        {stop && (
          <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
            Leave it as drawn
          </Button>
        )}
      </DialogFooter>
    </>
  );
}

// Ground behind a closed gap: outside the map, or part of it?
function OutsideForm({ question, sending, failed, onAnswer }: FormProps) {
  const area = areaOf(question);
  const stop = skipId(question);
  return (
    <>
      <DialogHeader>
        <DialogTitle>{question.question || "Is the tinted ground outside the map?"}</DialogTitle>
        <DialogDescription>
          {questionNote(question) ?? "Outside leaves it off the map; nothing you drew changes."}
        </DialogDescription>
      </DialogHeader>
      {area && <AreaOutline area={area} label="The ground behind the gap" tint="fill-amber-400/60 stroke-amber-600" />}
      <SendError failed={failed} />
      <DialogFooter className="sm:flex-wrap">
        {question.options.map((option) => (
          <Button
            key={option.id}
            variant={option.id === "outside" ? "default" : "outline"}
            disabled={sending}
            onClick={() => onAnswer(option.id)}
          >
            {sending && <Sending />}
            {option.label}
          </Button>
        ))}
        {stop && (
          <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
            Skip
          </Button>
        )}
      </DialogFooter>
    </>
  );
}

// Any other question: one button per option and the "none of these" answer.
function ChoiceForm({ question, sending, failed, onAnswer }: FormProps) {
  const stop = skipId(question);
  return (
    <>
      <DialogHeader>
        <DialogTitle>{question.question || "A question for you"}</DialogTitle>
      </DialogHeader>
      <div className="flex flex-col gap-2">
        {question.options.map((option) => (
          <Button
            key={option.id}
            variant="outline"
            className="justify-start"
            disabled={sending}
            onClick={() => onAnswer(option.id)}
          >
            {option.label}
          </Button>
        ))}
      </div>
      <SendError failed={failed} />
      {stop && (
        <DialogFooter>
          <Button variant="ghost" disabled={sending} onClick={() => onAnswer(stop)}>
            Skip
          </Button>
        </DialogFooter>
      )}
    </>
  );
}

// The area drawn from its coordinates when the server sent no picture; y points down like the layout.
// Gaps are dashed and in view; walls only give context, so they may run off the edge.
function AreaOutline({
  area,
  label = "Outline of the area",
  tint = "fill-primary/20 stroke-primary",
}: {
  area: Area;
  label?: string;
  tint?: string;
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
        className="max-h-60 w-full rounded-md border bg-muted"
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
                {size ?? `${Math.round(areaM2 ?? 0)}\u00a0m²`}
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
        {area.gaps.map(([a, b], i) => (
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
