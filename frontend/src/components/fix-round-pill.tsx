import type { RefObject } from "react";
import { Button } from "@/components/ui/button";
import type { FixRoundQuestion, OpeningsQuestion } from "@/lib/api";
import { ROUND_NAMES } from "@/lib/fix-round";

/** What stays on the map while the round's dialog is hidden: the round, and a button to bring the options back. */
export function FixRoundPill({
  question,
  onShow,
  showing = null,
  buttonRef,
}: {
  question: FixRoundQuestion | OpeningsQuestion;
  onShow: () => void;
  /** The number of the option whose After the map shows, if one was sent there. */
  showing?: number | null;
  /** Gets focus when the dialog hides. */
  buttonRef?: RefObject<HTMLButtonElement | null>;
}) {
  const count = question.options.length;
  const title =
    question.kind === "openings"
      ? "Openings: fences for the map's edge"
      : `Fix round ${question.round} of ${question.rounds}: ${ROUND_NAMES[question.round_kind] ?? question.round_kind}`;
  const note = showing !== null ? `Showing option ${showing} on the map` : count > 0 ? `${count} ${count === 1 ? "option" : "options"}` : null;
  return (
    <section
      aria-label="Fix round waiting for you"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border border-foreground bg-card px-3.5 py-2 text-card-foreground shadow-sheet"
    >
      <p className="mr-auto text-sm">
        <b className="font-heading font-semibold">{title}</b>
        {note && <span className="text-muted-foreground">{` · ${note}`}</span>}
      </p>
      <Button ref={buttonRef} onClick={onShow}>
        {showing !== null ? "Back to options" : count > 0 ? "Show options" : "Show the round"}
      </Button>
    </section>
  );
}
