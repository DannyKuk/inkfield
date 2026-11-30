"use client";

import { Badge } from "@/components/ui/badge";
import type { Check, RuleResult } from "@/lib/api";
import { sortRules } from "@/lib/map-2d";
import { cn } from "@/lib/utils";

export function RuleItem({
  rule,
  picked,
  onPick,
}: {
  rule: RuleResult;
  picked: boolean;
  /** Without it the rule is plain text, not a button. */
  onPick?: (id: number) => void;
}) {
  const body = (
    <>
      <span className="flex flex-wrap items-center gap-2 font-medium">
        <span>
          Rule {rule.id}: {rule.name}
        </span>
        {rule.passed ? (
          <Badge variant="secondary">holds</Badge>
        ) : (
          <Badge variant={rule.kind === "must" ? "destructive" : "outline"}>{rule.kind}</Badge>
        )}
      </span>
      <span className="text-muted-foreground">{rule.explanation}</span>
    </>
  );
  const box = "flex w-full flex-col gap-0.5 rounded-lg border p-2 text-left text-sm";
  return (
    <li>
      {onPick ? (
        <button
          type="button"
          aria-pressed={picked}
          onClick={() => onPick(rule.id)}
          data-rule={rule.id}
          className={cn(
            box,
            "outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50",
            picked && "border-ring bg-muted",
          )}
        >
          {body}
        </button>
      ) : (
        <div data-rule={rule.id} className={box}>
          {body}
        </div>
      )}
    </li>
  );
}

export function RuleList({
  check,
  picked = null,
  onPick,
}: {
  check: Pick<Check, "rules">;
  picked?: number | null;
  onPick?: (id: number) => void;
}) {
  const failing = sortRules(check.rules.filter((rule) => !rule.passed));
  const holding = sortRules(check.rules.filter((rule) => rule.passed));
  return (
    <section aria-label="Rule results" className="flex flex-col gap-2">
      <h3 className="flex flex-wrap items-baseline justify-between gap-2 text-sm font-medium">
        Rules
        <span className="text-xs font-normal text-muted-foreground">
          {failing.length ? `${failing.length} need work` : "All rules hold"}
        </span>
      </h3>
      {failing.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {failing.map((rule) => (
            <RuleItem key={rule.id} rule={rule} picked={picked === rule.id} onPick={onPick} />
          ))}
        </ul>
      )}
      {holding.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">
            {holding.length} {holding.length === 1 ? "rule holds" : "rules hold"}
          </summary>
          <ul className="mt-1.5 flex flex-col gap-1.5">
            {holding.map((rule) => (
              <RuleItem key={rule.id} rule={rule} picked={picked === rule.id} onPick={onPick} />
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
