export interface Totals {
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  seconds: number;
  failed: number;
  refused: number;
}

export interface Group extends Totals {
  key: string;
}

export interface RunGroup extends Totals {
  run_id: string;
  tag: string | null;
  source: "app" | "script";
  first: string;
  last: string;
}

export interface ErrorGroup {
  error: string;
  calls: number;
  cost_usd: number;
  refused: boolean;
}

export interface LatestCall {
  at: string;
  run_id: string;
  tag: string | null;
  source: "app" | "script";
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  seconds: number;
  error: string | null;
}

/** `GET /usage`: counts and money only, no prompts or keys. */
export interface UsageReport {
  totals: Totals;
  by_source: Group[];
  by_day: Group[];
  by_model: Group[];
  by_run: RunGroup[];
  by_error: ErrorGroup[];
  latest: LatestCall[];
}

export function formatUsd(value: number): string {
  return `$${value.toFixed(value >= 1 ? 2 : 4)}`;
}

export function formatSeconds(value: number): string {
  return value >= 120 ? `${(value / 60).toFixed(1)} min` : `${value.toFixed(1)} s`;
}

/** Points of the spend-over-time line in a `width` x `height` box, one per day, oldest first. */
export function spendLine(days: Group[], width: number, height: number): [number, number][] {
  const top = Math.max(...days.map((d) => d.cost_usd), 0);
  return days.map((day, i) => [
    days.length === 1 ? width / 2 : (i / (days.length - 1)) * width,
    top === 0 ? height : height - (day.cost_usd / top) * height,
  ]);
}
