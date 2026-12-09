// The shapes of landing/public/replay/whiteboard.json and bot-round.json.

export type Point = [number, number];

export interface Layout {
  version: number;
  size_m: [number, number];
  walls: { a: Point; b: Point }[];
  covers: { points: Point[]; height: "low" | "full"; fence?: boolean }[];
  markers: { spawn_a: Point; spawn_b: Point; objective: Point };
  theme: string | null;
  outside: Point[];
}

/** Win shares in percent, one decimal. */
export interface TeamA {
  /** Team A's share with team A at spawn A, as drawn. */
  normal: number;
  /** Team A's share with the sides swapped (team A at spawn B). */
  swapped: number;
  /** Spawn A's side over both arrangements, whichever team stood there; above the band it "leans A". */
  both: number;
}

/** `leans_a` and `leans_b` read the pooled `both` share; `verdict_text` adds " (borderline)" when the app does. */
export type Verdict ="fair" | "leans_a" | "leans_b" | "uneven";

export interface RuleRow {
  id: number;
  name: string;
  kind: "must" | "suggest";
  passed: boolean;
  explanation: string;
  /** Points to mark on the map; only on a failing rule. */
  location?: Point[];
}

export interface Card {
  label: string;
  actions: Record<string, unknown>[];
  fixes: number[];
  breaks: number[];
  borderline: boolean;
  note: string;
  /** The fix search's own test of the change; the re-test after Approve differs a little. */
  after: TeamA;
  /** The map Approve gives. */
  map?: string;
}

export type Step =
  | { kind: "photo" }
  | { kind: "read_question"; text: string; letters: string[]; answer: string }
  | { kind: "read"; map: string }
  | { kind: "check"; map: string; rules: RuleRow[]; failing: number[]; need_work: number }
  | {
      kind: "playtest";
      map: string;
      rounds_per_arrangement: number;
      team_a: TeamA;
      verdict: Verdict;
      verdict_text: string;
      bots: RuleRow;
      /** The file with the frames of one recorded round, on the as-read map. */
      watch?: string;
    }
  | {
      kind: "fix_round";
      round: number;
      round_kind: string;
      title: string;
      text: string;
      failing: number[];
      today: TeamA;
      card?: Card;
      no_safe_change?: true;
      tried?: string[];
      /** Not set on the branch round, where the visitor chooses. */
      answer?: "approve" | "skip";
    }
  | {
      kind: "retest";
      map: string;
      rules: RuleRow[];
      bots: RuleRow;
      team_a: TeamA;
      verdict: Verdict;
      verdict_text: string;
      failing: number[];
      need_work: number;
    }
  | { kind: "scene"; map: string; glb: string; theme: string; sky: string; note: string | null };

export interface Final {
  map: string;
  scene: string;
  verdict: Verdict;
  verdict_text: string;
  team_a: TeamA;
  failing: number[];
  failing_rules: { id: number; name: string }[];
  need_work: number;
}

export interface Choice {
  id: "approve" | "skip";
  label: string;
  steps: Step[];
  final: Final;
}

export interface Replay {
  schema: 1;
  sketch: string;
  photo: string;
  size_m: [number, number];
  /** The fair band in percent. */
  fair_band: [number, number];
  maps: Record<string, Layout>;
  /** The steps both choices share, ending at the branch round's card. */
  steps: Step[];
  choices: Choice[];
}

export interface BotRound {
  map: string;
  /** "normal": team A at spawn A as drawn; "swapped": team A at spawn B. */
  arrangement: "normal" | "swapped";
  team_at_spawn_a: "A" | "B";
  team_at_spawn_b: "A" | "B";
  /** The team at the `winner` spawn. */
  winner_team: "A" | "B";
  id: string;
  /** The spawn side that won. */
  winner: "spawn_a" | "spawn_b";
  how: string;
  seconds: number;
  plans: Record<string, string>;
  /** Seconds at each frame. */
  times: number[];
  /** `died` is the first frame the bot is dead in. */
  bots: { side: "spawn_a" | "spawn_b"; role: string; died: number | null }[];
  /** frames[t][bot] is the bot's position in metres. */
  frames: Point[][];
  shots: { frame: number; shooter: number; target: number; hit: boolean }[];
  kills: { frame: number; bot: number; pos: Point; by?: number | null }[];
}
