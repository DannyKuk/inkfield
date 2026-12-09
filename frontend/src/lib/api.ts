import type { Layout } from "@/lib/layout";
import type { UsageReport } from "@/lib/usage";

export type RunStatus = "queued" | "running" | "waiting" | "done" | "stalled" | "failed";

export interface QuestionOption {
  id: string;
  label: string;
  [extra: string]: unknown;
}

export interface Question {
  interrupt_id: string;
  round: number;
  question: string;
  options: QuestionOption[];
  skip: string;
  /** Set on the questions asked while reading a sketch and on the fix-round question. */
  kind?: string;
}

/** `suggestions`: an extra round (5 or 6) once the goal is met, for an open suggestion. */
export type FixRoundKind = "spawns" | "objective" | "obstacles" | "structure" | "suggestions";

/** Team A's win share with one side on each spawn; null when no bot round was decided. */
export interface SideResult {
  a_win_rate: number | null;
  a_win_ci95: [number, number] | null;
  /** The likely range holds 45% or 55%; absent in older runs. */
  borderline?: boolean;
}

/** One change of a fix option: `action` plus that action's parameters in metres. */
export interface FixAction {
  action: string;
  [param: string]: unknown;
}

/** A card of the fix-round question. */
export interface FixOption extends QuestionOption {
  /** The change cost: the sum of the actions' costs. */
  cost: number;
  actions: FixAction[];
  before: Layout;
  after: Layout;
  /** Spawns as laid out, then with the sides swapped. */
  normal: SideResult;
  swapped: SideResult;
  /** Spawn A's side's share over both arrangements, pooled as `TodayPlay`'s; absent in older runs. */
  spawn_a_win_rate?: number | null;
  kills_near_x: number | null;
  /** The bot test stopped at the tick cap, so it played fewer rounds than asked. */
  capped?: boolean;
  /** Bot rounds played per arrangement; older runs lack it. */
  rounds_played?: number | null;
  /** Ids of the rules that fail now and hold after the change. */
  fixes: number[];
  /** Ids of the rules that pass now and fail after the change, must and suggestions; absent in older runs. */
  breaks?: number[];
  /** Another playtest could flip the card's fair verdict; absent in older runs. */
  borderline?: boolean;
  /** Likely range of `spawn_a_win_rate` over the map's versions (X and spawns nudged); absent in older runs. */
  spawn_a_likely?: [number, number] | null;
  reason: string;
}

/** A line the cards draw on their Now map: a rule's sight line, or a walk to X. */
export interface CardLane {
  rule: number;
  kind: "sight" | "walk";
  points: Point[];
  /** Ids of the cards that clear the rule (rule 11: or move its gap). */
  options: string[];
  /** A walk's spawn, metres and seconds to X, and the map it is on; null on a sight line and in older runs. */
  spawn?: "A" | "B" | null;
  length_m?: number | null;
  time_s?: number | null;
  phase?: "now" | "after" | null;
  /** An after walk: rule 11 passes on the card's map. */
  clears?: boolean | null;
  /** A walk's rule 11 percentage on its map, and the rule's limit. */
  gap_pct?: number | null;
  limit_pct?: number | null;
}

/** The bots' numbers on the map as it is now. */
export interface TodayPlay {
  normal: SideResult;
  swapped: SideResult;
  spawn_a_win_rate: number | null;
  kills_near_x: number | null;
}

/** What the cards draw and compare with; a question asked before these were sent has neither. */
interface CardContext {
  lanes?: CardLane[];
  today?: TodayPlay | null;
}

/** An idea the agent tried that made no card: the change and why, both in plain words. */
export interface TriedIdea {
  idea: string;
  /** Why, as a short code for tests and logs; show `reason`. */
  code: string;
  reason: string;
}

/** What the run waits on at the end of a fix round; answer with an option id, `skip`, `stop` or `retry`. */
export interface FixRoundQuestion extends Question, CardContext {
  kind: "fix_round";
  options: FixOption[];
  rounds: number;
  round_kind: FixRoundKind;
  /** One short line for the Alert above the cards: which rules fail, what was tried, what this round may change. */
  escalation: string;
  /** The same line with the numbers behind each failing rule; missing or empty on an older question. */
  escalation_details?: string;
  /** Ids of the rules that still fail before this round; 12 is the bots' fairness goal. */
  failing: number[];
  /** Set when the round has no cards: nothing safe to change, or it could not finish. */
  problem: "no_safe_change" | "failed" | null;
  stop: string;
  /** Set only when `problem` is `failed`. */
  retry: string | null;
  /** Set by stub rounds only: says the problem is made up. */
  sample?: string | null;
  /** The first ideas that made no card; missing on a question from before they were kept. */
  tried?: TriedIdea[];
  /** Ideas past the listed ones. */
  tried_more?: number;
}

/** The Openings step after the fix rounds: a low fence per open gap; answer a card's id or `skip`. */
export interface OpeningsQuestion extends Question, CardContext {
  kind: "openings";
  options: FixOption[];
  /** Why a gap has no card; empty when each has one. */
  escalation: string;
  failing: number[];
  problem: null;
  stop: null;
  retry: null;
}

export function isFixRoundQuestion(question: Question): question is FixRoundQuestion {
  return question.kind === "fix_round";
}

/** A failing suggested rule the extra-round question lists; rule 8 once per failing check. */
export interface OpenSuggestion {
  rule: number;
  name: string;
  /** One sentence per failing check of the rule. */
  checks: string[];
  /** The extra round aims at it. */
  aimed: boolean;
}

/** The goal is met but rule 8 fails: try an extra round (the option `try`) or build the scene (`skip`). */
export interface SuggestionsQuestion extends Question {
  kind: "suggestions";
  /** The line above the list. */
  body: string;
  open: OpenSuggestion[];
  /** Time, cost and what may happen. */
  hint: string;
  /** The extra round a Yes runs, 1 or 2, of `extras`. */
  extra: number;
  extras: number;
  failing: number[];
  problem: null;
  stop: null;
  retry: null;
}

/** One entry per rule: runs saved before the grouping have an entry per check (`text`). */
export function groupOpen(open: readonly OpenSuggestion[]): OpenSuggestion[] {
  const byRule = new Map<number, OpenSuggestion>();
  for (const item of open) {
    const lines = item.checks ?? [(item as { text?: string }).text ?? item.name];
    const seen = byRule.get(item.rule);
    if (seen) seen.checks.push(...lines.filter((line) => !seen.checks.includes(line)));
    else byRule.set(item.rule, { ...item, checks: [...lines] });
  }
  return [...byRule.values()];
}

export function isSuggestionsQuestion(question: Question): question is SuggestionsQuestion {
  return question.kind === "suggestions" && Array.isArray((question as Partial<SuggestionsQuestion>).open);
}

/** A `progress` event of `propose_fixes`; the fields that do not fit the phase are null. */
export interface FixProgress {
  stage: "propose_fixes";
  progress: number;
  round: number;
  rounds: number;
  round_kind: FixRoundKind;
  phase: "ideas" | "testing" | "retest";
  option: number | null;
  options: number | null;
  bot_rounds_done: number | null;
  bot_rounds_total: number | null;
  /** A new plain-words line of what the agent is doing; null or absent (older runs) when none. */
  line?: string | null;
}

export interface RunVersion {
  version: number;
  stage: string;
  note: string;
  /** Made by `apply`: its fix round, the approved option id and its change cost; null for the others. */
  round?: number | null;
  option?: string | null;
  cost?: number | null;
  /** The approved card's win shares from its re-test; the playtest after it is a fresh run. */
  tested?: { normal: number | null; swapped: number | null; spawn_a_win_rate?: number | null } | null;
}

/** One time a stage ran; `read` and the stages that ask run more than once. */
export interface RunStage {
  stage: string;
  /** The fix round it ran in; null while reading the sketch. */
  round: number | null;
  /** The newest layout version when it ended; null while reading has no layout yet. */
  layout_version: number | null;
  /** ISO 8601 time, UTC. */
  started: string;
  /** How long it ran; for a stage that asks, until it asked. */
  seconds: number;
  /** Model spend while it ran. */
  cost_usd: number;
  /** `asked` paused on a question; `cancelled` was stopped by a server shutdown. */
  outcome: "done" | "asked" | "failed" | "cancelled";
}

export interface Run {
  id: string;
  created: string;
  updated: string;
  status: RunStatus;
  stage: string | null;
  cost_usd: number;
  error: string | null;
  question: Question | null;
  layout: Layout | null;
  versions: RunVersion[];
  /** Every stage run so far, oldest first. */
  stages: RunStage[];
  /** `stub`: the fix cards are a fixture, not checked against the map. */
  fix_rounds: "stub" | "luna" | "random";
  /** `replay`: the model answers are recorded ones. */
  model_mode: "live" | "record" | "replay" | "record_missing";
}

/** A point in metres (layout contract: origin top-left, y down). */
export type Point = [number, number];

/** One rule's finding; yes/no rules measure 1 ("yes") against 0. */
export interface RuleResult {
  id: number;
  name: string;
  /** A `suggest` rule never fails the check. */
  kind: "must" | "suggest";
  passed: boolean;
  value: number | null;
  threshold: number | null;
  unit: string;
  explanation: string;
  /** Where to mark the rule on the map. */
  location: Point[];
}

/** The rule results of a layout that is not a run. */
export interface LayoutCheck {
  /** Every `must` rule holds. */
  passed: boolean;
  rules: RuleResult[];
  /** Lines where the themed scenes stand their invisible wall (map edges); none for a closed outline. */
  barriers?: [Point, Point][];
}

export interface Check extends LayoutCheck {
  /** The layout version that was checked; compare with the run's newest `versions[].version`. */
  layout_version: number;
}

export type ConfidenceInterval = [number, number];

/** Rounds played from one arrangement of the spawns; team A starts at `spawn`. */
export interface PlaytestSide {
  spawn: "spawn_a" | "spawn_b";
  rounds: number;
  a_wins: number;
  b_wins: number;
  draws: number;
  /** Null when every round was a draw. */
  a_win_rate: number | null;
  a_win_ci95: ConfidenceInterval | null;
  /** The likely range holds 45% or 55%; only for 4000 rounds per side. */
  borderline?: boolean;
  kills: number;
  kills_near_x: number | null;
  first_contact_s: number | null;
  first_contact_rounds: number;
  round_s: number;
  /** Rounds per ending: elimination, capture, timeout. */
  endings: Record<string, number>;
}

/** Kills per cell over the map: `counts[row][col]`, origin top-left. */
export interface KillZones {
  cell_m: number;
  cols: number;
  rows: number;
  counts: number[][];
}

export interface Playtest {
  /** The layout version that was played; compare with the run's newest `versions[].version`. */
  layout_version: number;
  /** Per arrangement. */
  rounds: number;
  normal: PlaytestSide;
  swapped: PlaytestSide;
  spawn_a_win_rate: number | null;
  spawn_a_win_ci95: ConfidenceInterval | null;
  /** Likely range of `spawn_a_win_rate` over the map's versions (X and spawns nudged); absent in older runs. */
  spawn_a_likely?: ConfidenceInterval | null;
  /** Per version of the map: the spawn_a side's wins and decided rounds; absent in older runs. */
  versions?: [number, number][] | null;
  kills_near_x: number | null;
  first_contact_s: number | null;
  round_s: number;
  kill_zones: KillZones;
  near_x_m: number;
  batches: { seed: number; rounds: number }[];
  /** All three win shares are in the fair band. */
  fair: boolean;
  /** Another playtest could flip `fair`. */
  borderline?: boolean;
}

export type SpawnSide = "spawn_a" | "spawn_b";
type Point2 = [number, number];

/** A round the playtest played, offered to watch; `id` goes to `getRoundFrames`. */
export interface RoundPick {
  id: string;
  /** The spawn marker the winning team started at; null for a draw. */
  winner: SpawnSide | null;
  how: "elimination" | "capture" | "timeout";
  seconds: number;
  kills: number;
}

export interface Rounds {
  layout_version: number;
  rounds: RoundPick[];
}

/** One round, frame by frame: where each of the ten bots stood, in metres on the drawing. */
export interface RoundFrames {
  id: string;
  layout_version: number;
  winner: SpawnSide | null;
  how: RoundPick["how"];
  seconds: number;
  plans: Partial<Record<SpawnSide, string>>;
  /** The second of each frame. */
  times: number[];
  bots: { side: SpawnSide; role: string; /** First frame it is dead in. */ died: number | null }[];
  /** `frames[k][i]`: bot `i` in frame `k`. */
  frames: Point2[][];
  shots: { frame: number; shooter: number; target: number; hit: boolean }[];
  /** `by`: the bot whose hit took its last HP. */
  kills: { frame: number; bot: number; pos: Point2; by?: number | null }[];
}

export type SceneFile = "glb" | "preview";

/** Ink the reader left out of the map; more kinds may come, so a client shows an unknown one as plain left-out ink. */
export interface LeftOutInk {
  kind: "specks" | "note" | (string & {});
  /** x, y, width, height in metres, origin top-left, y down. */
  box: readonly [number, number, number, number];
}

/** The scene in one theme; the paths are on the API (`sceneFileUrl` makes full URLs). */
export interface SceneTheme {
  name: string;
  glb: string;
  preview: string;
  /** The theme's sky colour as sRGB hex, for the viewer's background. */
  sky: string;
}

export interface Scene {
  /** The layout version the scene was built from; compare with the run's newest `versions[].version`. */
  layout_version: number;
  /** The theme to show first. */
  theme: string;
  /** Every theme the scene was built in, `theme` first. */
  themes: SceneTheme[];
  /** Why the rounds ended without meeting the goal; null when the goal was met. */
  note?: string | null;
}

/** One event of a run; `id` is missing on the closing events the server makes up for idle runs. */
export type RunEvent = { id?: number } & (
  | { event: "stage_started"; data: { stage: string } }
  | { event: "progress"; data: { stage: string; progress: number } | FixProgress }
  | { event: "stage_finished"; data: { stage: string } }
  | { event: "question"; data: Question }
  | { event: "finished"; data: { status: RunStatus; cost_usd: number } }
  | { event: "error"; data: { stage: string | null; message: string } }
  /** A saved edit: the run goes on from the rule check with this layout version. */
  | { event: "edited"; data: { version: number } }
);

export const EVENT_NAMES = [
  "stage_started",
  "progress",
  "stage_finished",
  "question",
  "finished",
  "error",
  "edited",
] as const satisfies readonly RunEvent["event"][];

export interface ErrorDetail {
  loc: string[];
  message: string;
  type: string;
}

/** Any failed call: the server's error body, or `network_error` / `http_error` when it sent none. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ErrorDetail[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const DEFAULT_API_URL = "http://localhost:8000";

export function apiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_URL || DEFAULT_API_URL;
}

export interface ApiOptions {
  baseUrl?: string;
  fetch?: typeof fetch;
}

export function createApi({ baseUrl = apiBaseUrl(), fetch: fetchFn }: ApiOptions = {}) {
  const root = baseUrl.replace(/\/+$/, "");

  async function call<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await (fetchFn ?? fetch)(`${root}${path}`, init);
    } catch {
      throw new ApiError(0, "network_error", "the server could not be reached");
    }
    if (response.ok) return (await response.json()) as T;
    throw await errorFrom(response);
  }

  const post = <T>(path: string, body: BodyInit, headers?: HeadersInit) =>
    call<T>(path, { method: "POST", body, headers });

  return {
    baseUrl: root,
    /** Starts a run from a sketch photo; the server strips its metadata. */
    createRunFromImage: (image: Blob) => {
      const form = new FormData();
      form.append("image", image);
      return post<Run>("/runs", form); // no Content-Type: the browser adds the multipart boundary
    },
    createRunFromLayout: (layout: Layout) =>
      post<Run>("/runs", JSON.stringify({ layout }), { "Content-Type": "application/json" }),
    getRun: (id: string) => call<Run>(`/runs/${encodeURIComponent(id)}`),
    /** The layout of one map version of the run (version 1 is what Read found). */
    getLayoutVersion: (id: string, version: number) =>
      call<Layout>(`/runs/${encodeURIComponent(id)}/layout/${version}`),
    answerRun: (id: string, interruptId: string, answer: string) =>
      post<Run>(
        `/runs/${encodeURIComponent(id)}/answer`,
        JSON.stringify({ interrupt_id: interruptId, answer }),
        { "Content-Type": "application/json" },
      ),
    /** Saves an edited layout as a new version and runs again from the rule check; 202 with the run. */
    saveLayout: (id: string, layout: Layout, baseVersion: number) =>
      post<Run>(
        `/runs/${encodeURIComponent(id)}/layout`,
        JSON.stringify({ layout, base_version: baseVersion }),
        { "Content-Type": "application/json" },
      ),
    /** Rule results of a layout that is not a run; nothing is saved. */
    checkLayout: (layout: Layout, signal?: AbortSignal) =>
      call<LayoutCheck>("/check", {
        method: "POST",
        body: JSON.stringify({ layout }),
        headers: { "Content-Type": "application/json" },
        signal,
      }),
    /** The private spend report; an `ApiError` `not_found` while `USAGE_DASHBOARD` is off. */
    getUsage: (latest = 50) => call<UsageReport>(`/usage?latest=${latest}`),
    eventsUrl: (id: string) => `${root}/runs/${encodeURIComponent(id)}/events`,
    /** Rule results of the last checked layout; an `ApiError` `not_ready` before the check ran. */
    getCheck: (id: string) => call<Check>(`/runs/${encodeURIComponent(id)}/check`),
    /** Bot numbers of the last played layout; `not_ready` before the playtest ran. */
    getPlaytest: (id: string) => call<Playtest>(`/runs/${encodeURIComponent(id)}/playtest`),
    /** A few rounds of the last playtest to watch, a win for each side among them. */
    getRounds: (id: string) => call<Rounds>(`/runs/${encodeURIComponent(id)}/rounds`),
    /** One of those rounds, replayed from its seed; the same id gives the same frames. */
    getRoundFrames: (id: string, round: string) =>
      call<RoundFrames>(`/runs/${encodeURIComponent(id)}/rounds/${encodeURIComponent(round)}/frames`),
    /** Full URL of the sheet picture the reader read, as wide as the map; a 404 when the run has none. */
    sketchUrl: (id: string) => `${root}/runs/${encodeURIComponent(id)}/sketch.png`,
    /** Pen specks and set-aside writing the reader left off the map; empty for a run with none. */
    getLeftOut: async (id: string) =>
      (await call<{ left_out: LeftOutInk[] }>(`/runs/${encodeURIComponent(id)}/left-out`)).left_out,
    /** The built scene; `not_ready` until the scene stage is done. */
    getScene: (id: string) => call<Scene>(`/runs/${encodeURIComponent(id)}/scene`),
    /** Full URL of a scene file: load the `.glb` in the viewer, show the preview in an `<img>`. */
    sceneFileUrl: (id: string, theme: string, file: SceneFile) =>
      `${root}/runs/${encodeURIComponent(id)}/scene/${encodeURIComponent(theme)}.${file === "glb" ? "glb" : "png"}`,
  };
}

export type Api = ReturnType<typeof createApi>;

async function errorFrom(response: Response): Promise<ApiError> {
  try {
    const { error } = await response.json();
    if (typeof error?.code === "string" && typeof error?.message === "string") {
      return new ApiError(response.status, error.code, error.message, error.details);
    }
  } catch {
    // not JSON (a proxy's error page, say): fall through
  }
  return new ApiError(response.status, "http_error", response.statusText || "request failed");
}
