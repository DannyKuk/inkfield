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
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Question } from "@/lib/api";
import {
  areaOf,
  candidates,
  encodeLetterAnswer,
  imageSrc,
  letterProblems,
  LETTERS,
  questionImage,
  questionKind,
  skipId,
  suggestion,
  type Area,
  type Mark,
} from "@/lib/question";

interface QuestionDialogProps {
  question: Question;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Sending the answer; the buttons stay disabled until the question changes. */
  sending: boolean;
  failed: boolean;
  onAnswer: (answer: string) => void;
}

/** The run's question as a modal; it stays open until answered, Esc only hides it. */
export function QuestionDialog({ question, open, onOpenChange, ...rest }: QuestionDialogProps) {
  const kind = questionKind(question);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} disablePointerDismissal>
      <DialogContent showCloseButton={false} className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        {/* The key gives each question fresh choices. */}
        {kind === "letters" ? (
          <LetterForm key={question.interrupt_id} question={question} {...rest} />
        ) : kind === "area" ? (
          <AreaForm key={question.interrupt_id} question={question} {...rest} />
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
function AreaOutline({ area }: { area: Area }) {
  const xs = area.polygon.map(([x]) => x);
  const ys = area.polygon.map(([, y]) => y);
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
        aria-label="Outline of the area"
        viewBox={box.join(" ")}
        className="max-h-60 w-full rounded-md border bg-muted"
      >
        <polygon
          points={area.polygon.map((p) => p.join(",")).join(" ")}
          className="fill-primary/20 stroke-primary"
          strokeWidth={box[2] / 100}
          strokeLinejoin="round"
        />
      </svg>
      {area.areaM2 !== undefined && (
        <figcaption className="text-sm text-muted-foreground">
          About {Math.round(area.areaM2)} m²
        </figcaption>
      )}
    </figure>
  );
}
