import {
  isFixRoundQuestion,
  type Check,
  type FixOption,
  type KillZones,
  type OpeningsQuestion,
  type Playtest,
  type Point,
  type RuleResult,
  type RunEvent,
  type RunVersion,
  type Scene,
} from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { fairness } from "@/components/fairness-bar";
import { costText, ROUND_NAMES } from "@/lib/fix-round";
import { plainRuleWords } from "@/lib/map-2d";
import { allFenced, FENCE_ALL, type RoundEntry } from "@/lib/round-history";
import { themeLabel } from "@/lib/scene-view";

/** The id of a stage's button and of the panel it opens, for aria-controls and for returning focus. */
export const stageButtonId = (key: string) => `stage-button-${key}`;
export const STAGE_PANEL_ID = "stage-details";

export type DetailKey = "read" | "check" | "playtest" | "fix" | "scene";

/** The stages that open: finished ones, and the ones skipped because they were not needed. */
export const canOpen = (status: string) => status === "done" || status === "skipped";

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What a stage does, in two lines; the rule count comes from the run. */
export function howItWorks(key: DetailKey, ruleCount?: number): string {
  switch (key) {
    case "read":
      // not-a-prompt: help text shown to the user
      return "Code finds the ink lines in your photo and turns them into walls, covers and marks. A small model only decides which mark is A, B or X, and the run asks you when it can't tell.";
    case "check":
      return `Code checks ${ruleCount ? `${ruleCount} map rules` : "the map rules"} in milliseconds, with no model. Must rules have to pass; suggestions are good practice. The bots' fairness goal is judged after Playtest.`;
    case "playtest":
      // not-a-prompt: help text shown to the user
      return "Bots play short rounds on the map, first from spawn A, then with the sides swapped, on fixed seeds, so the same map always gives the same result. It compares versions of your map; it does not predict real players.";
    case "fix":
      // not-a-prompt: help text shown to the user
      return "Each round may change one kind of thing, cheapest first: spawns, then X, then cover, then walls. A model proposes changes, code checks them, bots test the best ones, and you pick.";
    case "scene":
      return "Blender builds the 3D map from the newest version of the map, in every theme. Any theme can be downloaded as a .glb file.";
  }
}

const newest = (versions: readonly RunVersion[]) => versions.reduce((top, v) => Math.max(top, v.version), 0);

export interface ReadFound {
  walls: number;
  fullCovers: number;
  lowCovers: number;
  /** The marks the layout holds: A, B and X when each is there. */
  marks: string[];
  /** The map has changed since Read made it (a fix or an edit), so the counts are for the map now. */
  changed: boolean;
  version: number;
  /** The questions the run asked while reading, in order. */
  questions: string[];
}

/** Version 1 is what Read made; the counts are for the newest layout, so a later version is flagged. */
export function readFound(layout: Layout, versions: readonly RunVersion[], events: readonly RunEvent[]): ReadFound {
  const seen = new Set<string>();
  const questions: string[] = [];
  for (const event of events) {
    if (event.event !== "question") continue;
    const q = event.data;
    if (q.kind === "fix_round" || q.kind === "openings" || seen.has(q.interrupt_id)) continue;
    seen.add(q.interrupt_id);
    questions.push(plainRuleWords(q.question));
  }
  const top = newest(versions);
  return {
    walls: layout.walls.length,
    fullCovers: layout.covers.filter((c) => c.height === "full" && !c.fence).length,
    lowCovers: layout.covers.filter((c) => c.height === "low" && !c.fence).length,
    marks: (["A", "B", "X"] as const).filter((_, i) => !!layout.markers[(["spawn_a", "spawn_b", "objective"] as const)[i]]),
    changed: top > 1,
    version: top || 1,
    questions,
  };
}

export interface CheckFound {
  /** The layout version the rules were checked on. */
  version: number;
  /** The newest map was checked; false once a fix or an edit made a newer one. */
  current: boolean;
  headline: string;
  failing: RuleResult[];
  passing: RuleResult[];
  total: number;
}

export function checkFound(check: Check, versions: readonly RunVersion[]): CheckFound {
  const failing = check.rules.filter((r) => !r.passed);
  const passing = check.rules.filter((r) => r.passed);
  const musts = failing.filter((r) => r.kind === "must").length;
  const suggests = failing.length - musts;
  const parts: string[] = [];
  if (musts) parts.push(`${count(musts, "must rule")} ${musts === 1 ? "fails" : "fail"}`);
  if (suggests) parts.push(`${count(suggests, "suggestion")} not met`);
  const headline = failing.length
    ? `${parts.join(", ")}; ${passing.length} pass.`
    : `All ${count(check.rules.length, "rule")} pass.`;
  return {
    version: check.layout_version,
    current: check.layout_version === (newest(versions) || check.layout_version),
    headline,
    failing,
    passing,
    total: check.rules.length,
  };
}

/** "Rule 3 still fails", "Rules 3 and 12 still fail"; empty for none. */
function stillFailing(ids: readonly number[]): string {
  if (!ids.length) return "";
  if (ids.length === 1) return `Rule ${ids[0]} still fails`;
  return `Rules ${ids.slice(0, -1).join(", ")} and ${ids.at(-1)} still fail`;
}

const list = (items: string[]) => (items.length < 3 ? items.join(" and ") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);

const MARK_NAMES = { spawn_a: "spawn A", spawn_b: "spawn B", objective: "X" } as const;

export interface KillWords {
  /** Where the fights happen, in one sentence; null when no kill was recorded. */
  where: string | null;
  /** The share of kills close to X, if the bots measured it. */
  nearX: string | null;
  /** The deadliest cell, or that several tie. */
  hotspot: string | null;
}

/**
 * Kill zones in plain words, from the counts alone: the mark most kills are nearest to, the share near X and the deadliest cell.
 * Equal counts are named together or reported as a tie, never silently ordered.
 */
export function killWords(
  zones: KillZones,
  markers: Layout["markers"],
  nearXShare: number | null,
  nearXMetres: number,
): KillWords {
  const marks = (Object.keys(MARK_NAMES) as (keyof typeof MARK_NAMES)[]).map((key) => ({
    key,
    at: markers[key] as Point,
    kills: 0,
  }));
  let total = 0;
  let hottest = 0;
  let hotCells: Point[] = [];
  zones.counts.forEach((row, r) =>
    row.forEach((kills, c) => {
      if (!(kills > 0)) return;
      const centre: Point = [(c + 0.5) * zones.cell_m, (r + 0.5) * zones.cell_m];
      const away = (m: (typeof marks)[number]) => Math.hypot(centre[0] - m.at[0], centre[1] - m.at[1]);
      const near = marks.reduce((best, m) => (away(m) < away(best) ? m : best));
      near.kills += kills;
      total += kills;
      if (kills > hottest) {
        hottest = kills;
        hotCells = [centre];
      } else if (kills === hottest) hotCells.push(centre);
    }),
  );
  const nearX =
    nearXShare === null ? null : `${Math.round(nearXShare * 100)}% of kills happen within ${Math.round(nearXMetres)} m of X.`;
  if (total === 0) return { where: null, nearX, hotspot: null };

  const most = Math.max(...marks.map((m) => m.kills));
  const leaders = marks.filter((m) => m.kills === most).map((m) => MARK_NAMES[m.key]);
  const share = Math.round((most / total) * 100);
  const where =
    leaders.length > 1
      ? `Kills are split between ${list(leaders)} (${share}% each).`
      : most / total > 0.5
        ? `Most kills (${share}%) happen closest to ${leaders[0]}.`
        : `Kills are spread out: the biggest share (${share}%) is closest to ${leaders[0]}.`;
  const hotspot =
    hotCells.length === 1
      ? `The deadliest spot is around (${Math.round(hotCells[0][0])}, ${Math.round(hotCells[0][1])}) m: ${count(hottest, "kill")} in one ${zones.cell_m} m square.`
      : `${hotCells.length} squares tie for the most kills (${hottest} each).`;
  return { where, nearX, hotspot };
}

export interface PlaytestFound {
  /** The same call as the Bots sheet makes. */
  verdict: string;
  /** Rounds per arrangement, and in all. */
  roundsEach: number;
  roundsAll: number;
  version: number;
  current: boolean;
  /** Seconds until the bots first meet, and how long a round lasts. */
  firstContact: string | null;
  roundLength: string;
}

export function playtestFound(playtest: Playtest, versions: readonly RunVersion[]): PlaytestFound {
  const lean = fairness(playtest.spawn_a_win_rate);
  const verdict = playtest.fair
    ? "The map looks fair to the bots."
    : lean === "Leans A"
      ? "Spawn A's side wins too often."
      : lean === "Leans B"
        ? "Spawn B's side wins too often."
        : "Not fair from both sides.";
  return {
    verdict,
    roundsEach: playtest.rounds,
    roundsAll: playtest.rounds * 2,
    version: playtest.layout_version,
    current: playtest.layout_version === (newest(versions) || playtest.layout_version),
    firstContact: playtest.first_contact_s === null ? null : `${playtest.first_contact_s.toFixed(1)} s`,
    roundLength: `${playtest.round_s.toFixed(1)} s`,
  };
}

export interface FixRoundLine {
  key: string;
  /** "Round 1" or "Openings". */
  round: string;
  /** What the round could change, in a word: "Spawns", "Obstacles". */
  kind: string | null;
  /** The choice, in words. */
  choice: string;
  /** Why the option was picked: its reason. */
  why: string | null;
  /** One short line on what the round was about, when there is no reason to give (a skipped round). */
  about: string | null;
  /** The rest of it, folded. */
  detail: string | null;
  cost: string | null;
  fixes: number[];
}

interface Asked {
  round: number | null;
  openings: boolean;
  options: FixOption[];
  escalation: string;
  failing: number[];
  /** How many saved edits came before; the rounds start over after each. */
  pass: number;
}

function askedRounds(events: readonly RunEvent[]): Asked[] {
  const asked: Asked[] = [];
  let pass = 0;
  for (const event of events) {
    if (event.event === "edited") pass += 1;
    if (event.event !== "question") continue;
    const q = event.data;
    if (isFixRoundQuestion(q)) {
      asked.push({ round: q.round, openings: false, options: q.options, escalation: q.escalation, failing: q.failing, pass });
    } else if (q.kind === "openings") {
      const o = q as OpeningsQuestion;
      asked.push({ round: null, openings: true, options: o.options, escalation: o.escalation, failing: o.failing, pass });
    }
  }
  return asked;
}

/** Each answered round as a line: what was chosen and why, from the history and the questions the run asked. */
export function fixRoundLines(entries: readonly RoundEntry[], events: readonly RunEvent[]): FixRoundLine[] {
  const asked = askedRounds(events);
  let cursor = 0;
  return entries.map((entry, i) => {
    // Entries and questions both run oldest first, and rounds start over after an edit, so each entry takes the
    // next question of its round. A retried round asks again straight after: the newest of those was answered.
    const at = asked.findIndex((q, n) => n >= cursor && (entry.openings ? q.openings : !q.openings && q.round === entry.round));
    let end = at;
    while (at >= 0 && asked[end + 1] && asked[end + 1].openings === asked[at].openings && asked[end + 1].round === asked[at].round && asked[end + 1].pass === asked[at].pass) end += 1;
    const question = at >= 0 ? asked[end] : undefined;
    if (at >= 0) cursor = end + 1;
    const round = entry.openings ? "Openings" : `Round ${entry.round}`;
    const kind = entry.openings || !entry.kind ? null : ROUND_NAMES[entry.kind];
    const key = `${entry.round}.${i}`;
    const lead = question?.escalation ? plainRuleWords(question.escalation) : null;
    if (entry.outcome === "approved") {
      const option = entry.option ? question?.options.find((o) => o.id === entry.option) : undefined;
      const all = entry.openings && entry.option === FENCE_ALL;
      return {
        key,
        round,
        kind,
        choice: all ? allFenced(entry.label) : plainRuleWords(entry.label ?? "A change was approved"),
        why: option?.reason ? plainRuleWords(option.reason) : null,
        about: null,
        detail: option?.reason ? null : lead,
        cost: entry.cost === null ? null : costText(entry.cost),
        fixes: option?.fixes ?? [],
      };
    }
    const choice = entry.openings
      ? "Kept the openings open"
      : entry.outcome === "skipped"
        ? "Skipped, nothing changed"
        : "Stopped fixing here";
    const about = question?.failing.length ? `${stillFailing(question.failing)}.` : null;
    return { key, round, kind, choice, why: null, about, detail: lead, cost: null, fixes: [] };
  });
}

export interface SceneFound {
  version: number;
  current: boolean;
  themes: string[];
  first: string;
  note: string | null;
}

export function sceneFound(scene: Scene, versions: readonly RunVersion[]): SceneFound {
  return {
    version: scene.layout_version,
    current: scene.layout_version === (newest(versions) || scene.layout_version),
    themes: scene.themes.map((t) => themeLabel(t.name)),
    first: themeLabel(scene.theme),
    note: scene.note ? plainRuleWords(scene.note) : null,
  };
}
