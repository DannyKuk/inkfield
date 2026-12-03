import { FAIR_BAND, ratePercent as percent } from "@/lib/map-2d";
import { cn } from "@/lib/utils";

export { FAIR_BAND, percent };

export type Fairness = "Fair" | "Leans A" | "Leans B";
export type BarWord = Fairness | "Borderline";

/** The word for one win share of team A (0 to 1); null when no round was decided. */
export function fairness(rate: number | null): Fairness | null {
  if (rate === null) return null;
  if (rate > FAIR_BAND[1]) return "Leans A";
  if (rate < FAIR_BAND[0]) return "Leans B";
  return "Fair";
}

/** The bar's word: "Borderline" when its range holds 45% or 55%, else the share's own word. */
export function barWord(rate: number | null, borderline?: boolean): BarWord | null {
  return rate !== null && borderline ? "Borderline" : fairness(rate);
}

const tenth = (n: number) => (n * 100).toFixed(1);

const clip = (share: number) => Math.min(100, Math.max(0, share * 100));
const at = (share: number) => `${clip(share)}%`;
const span = (lo: number, hi: number) => ({ left: at(lo), width: `${clip(hi) - clip(lo)}%` });

/**
 * One win share on a 0-100% line: the fair band, a 50% mark, the likely range as a band, a dot and a word.
 * `rate` is team A's share of the decided rounds, `interval` its 95% range, both 0 to 1.
 */
export function FairnessBar({
  label,
  rate,
  interval,
  borderline,
  className,
}: {
  label: string;
  rate: number | null;
  interval?: readonly [number, number] | null;
  /** The range holds 45% or 55%: the word says so instead of Fair or Leans. */
  borderline?: boolean;
  className?: string;
}) {
  const word = barWord(rate, borderline);
  const range = interval ? `likely ${tenth(interval[0])}-${tenth(interval[1])}%` : null;
  return (
    <div className={cn("flex flex-col gap-1", className)} data-fairness={word ?? "none"}>
      <p className="flex flex-wrap items-baseline justify-between gap-x-2 text-sm">
        <span>{label}</span>
        <span className="flex items-baseline gap-1.5">
          {word ? (
            <>
              <span className={cn("font-hand text-base leading-tight font-bold", word === "Fair" ? "text-ok" : word === "Borderline" ? "text-should" : "text-primary")}>{word}</span>
              <span className="font-semibold tabular-nums">{percent(rate!)}%</span>
              {range && <span className="text-xs text-muted-foreground tabular-nums">{range}</span>}
            </>
          ) : (
            <span className="text-muted-foreground">no decided rounds</span>
          )}
        </span>
      </p>
      <div aria-hidden className="relative h-2.5 border border-border bg-muted">
        <span
          data-part="fair"
          className="absolute inset-y-0 border-x border-ok bg-ok/15"
          style={span(FAIR_BAND[0], FAIR_BAND[1])}
        />
        <span data-part="even" className="absolute -inset-y-0.5 w-px bg-ok" style={{ left: at(0.5) }} />
        {interval && (
          <span
            data-part="range"
            className="absolute top-1/2 h-1 -translate-y-1/2 bg-foreground/45"
            style={span(interval[0], interval[1])}
          />
        )}
        {rate !== null && (
          <span
            data-part="rate"
            className="absolute top-1/2 size-2.5 -translate-1/2 rounded-full border border-card bg-foreground"
            style={{ left: at(rate) }}
          />
        )}
      </div>
      <div aria-hidden className="relative h-3 font-mono text-[0.625rem] leading-3 text-muted-foreground">
        <span className="absolute left-0">B wins</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(FAIR_BAND[0]) }}>45</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(0.5) }}>50</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(FAIR_BAND[1]) }}>55</span>
        <span className="absolute right-0">A wins</span>
      </div>
    </div>
  );
}

/** The key under one or more bars: what the band and the range mean. */
export function FairnessKey({ rounds }: { rounds?: number }) {
  return (
    <p className="text-xs text-muted-foreground">
      50% is even. Fair is 45-55% (the green band). The grey band is where the true share likely sits
      {rounds ? ` after ${rounds} rounds` : ""}.
    </p>
  );
}
