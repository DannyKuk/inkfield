"use client";

import { Check, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Badge } from "@/components/ui/badge";
import type { Check as CheckResult, RuleResult } from "@/lib/api";
import { ruleExplanation, sortRules } from "@/lib/map-2d";
import { useRuleLight } from "@/lib/rule-light";
import { scrollWithin } from "@/lib/scroll-within";
import { cn } from "@/lib/utils";

// A ticked or crossed box, coloured by how much the rule matters.
function Mark({ rule }: { rule: RuleResult }) {
  return (
    <span
      aria-hidden
      className={cn(
        "mt-0.5 grid size-3.5 shrink-0 place-items-center border-[1.5px]",
        rule.passed ? "border-ok text-ok" : rule.kind === "must" ? "border-destructive text-destructive" : "border-should text-should",
      )}
    >
      {rule.passed ? <Check className="size-2.5 stroke-[3.5]" /> : <X className="size-2.5 stroke-[3.5]" />}
    </span>
  );
}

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
  const button = useRef<HTMLButtonElement>(null);
  const { lit, setLit } = useRuleLight();
  const lighted = lit === rule.id;
  // A rule picked from a dot on the 3D model may be out of view in a long list.
  useEffect(() => {
    if (picked) if (button.current) scrollWithin(button.current);
  }, [picked]);
  const body = (
    <>
      <span className="flex items-start gap-2">
        <Mark rule={rule} />
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-1.5 font-semibold">
          <span className="sr-only">Rule </span>
          <span className="font-mono text-xs font-medium text-muted-foreground">{rule.id}</span>
          <span className="sr-only">:</span> {rule.name}
        </span>
        {!rule.passed && (
          <Badge variant={rule.kind === "must" ? "destructive" : "should"} className="font-mono text-[0.625rem] uppercase">
            {rule.kind}
          </Badge>
        )}
      </span>
      <span className="pl-5.5 text-muted-foreground">{ruleExplanation(rule)}</span>
    </>
  );
  const box = "flex w-full flex-col gap-0.5 px-3.5 py-2 text-left text-sm";
  return (
    <li className="border-t first:border-t-0">
      {onPick ? (
        <button
          ref={button}
          type="button"
          aria-pressed={picked}
          aria-label={`Rule ${rule.id}: ${rule.name}${rule.passed ? "" : ` (${rule.kind})`}. ${ruleExplanation(rule)}`}
          onClick={() => onPick(rule.id)}
          data-rule={rule.id}
          data-lit={lighted}
          onPointerEnter={() => setLit(rule.id)}
          onPointerLeave={() => setLit(null)}
          onFocus={() => setLit(rule.id)}
          onBlur={() => setLit(null)}
          className={cn(
            box,
            "outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset",
            (picked || lighted) && "bg-accent",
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

/** The rules section of a sheet: a title row, the failing rules first, the passing ones folded. */
export function RuleList({
  check,
  picked = null,
  onPick,
}: {
  check: Pick<CheckResult, "rules">;
  picked?: number | null;
  onPick?: (id: number) => void;
}) {
  const failing = sortRules(check.rules.filter((rule) => !rule.passed));
  const holding = sortRules(check.rules.filter((rule) => rule.passed));
  return (
    <section aria-label="Rule results" className="flex flex-col">
      <h3 className="flex flex-wrap items-baseline justify-between gap-2 px-3.5 py-2.5 font-heading text-base font-semibold">
        Rules
        <span className="font-mono text-xs font-normal text-muted-foreground">
          {failing.length ? `${failing.length} need work` : "All rules pass"}
        </span>
      </h3>
      {failing.length > 0 && (
        <ul className="flex flex-col border-t">
          {failing.map((rule) => (
            <RuleItem key={rule.id} rule={rule} picked={picked === rule.id} onPick={onPick} />
          ))}
        </ul>
      )}
      {holding.length > 0 && (
        <details className="border-t text-sm">
          <summary className="cursor-pointer px-3.5 py-2">
            {holding.length} {holding.length === 1 ? "rule passes" : "rules pass"}
          </summary>
          <ul className="flex flex-col border-t">
            {holding.map((rule) => (
              <RuleItem key={rule.id} rule={rule} picked={picked === rule.id} onPick={onPick} />
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
