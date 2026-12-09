// The replay's steps as the panel shows them, built from the saved run; no rendering here.
import type { BotRound, Card, Replay, RuleRow, Step, TeamA } from "./data.ts";
import { planMarks, type Marks } from "./marks.ts";
import { planRound, type RoundPlan } from "./round.ts";

export type ChoiceId = "approve" | "skip";

export const STAGES = ["Read", "Check", "Playtest", "Fix rounds", "Scene"] as const;

/** What the 3D view shows: the photo, the ink model of a saved map, or the themed scene. */
export type View =
  | { kind: "photo" }
  /** `before`: the map the change is marked against. */
  | { kind: "ink"; map: string; before?: string }
  | { kind: "scene"; map: string; glb: string; sky: string; theme: string };

export interface CardView {
  title: string;
  label: string;
  note: string;
  today: number;
  after: number;
  borderline: boolean;
  /** The visitor's card, with Approve and Skip; otherwise the saved run answered it. */
  ask: boolean;
}

export interface Beat {
  id: string;
  kind: Step["kind"];
  /** Index into STAGES. */
  stage: number;
  view: View;
  eyebrow: string;
  headline: string;
  lines: string[];
  /** Failing rules: the name and the check's own words. */
  rules?: { id: number; name: string; kind: "must" | "suggest"; explanation: string }[];
  /** The failing rules' saved places, marked on this step's map. */
  marks?: Marks;
  /** Bot numbers now, and before the change when the step follows one. */
  numbers?: { now: TeamA; before?: TeamA };
  card?: CardView;
  /** The run waits here for the visitor's choice. */
  stop?: true;
  /** A recorded bot round that can be played on the map at this step. */
  watch?: string;
  /** The round as this step plays it; the step lasts until it has played and can be read. */
  round?: RoundPlan;
  /** How long the step stays before the next one, in milliseconds. */
  ms: number;
}

// A calm pace: longer text stays longer.
function dwell(beat: Omit<Beat, "ms">): number {
  const words = [beat.headline, ...beat.lines, ...(beat.rules ?? []).flatMap((r) => [r.name, r.explanation])].join(" ").split(/\s+/).length;
  return Math.min(14_000, Math.max(5_000, 2_500 + words * 160));
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const listed = (items: string[]) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);

function needWork(rules: RuleRow[], bots: RuleRow, count: number): string {
  if (!count) return "Every rule passes.";
  const names = [...rules.filter((r) => !r.passed), ...(bots.passed ? [] : [bots])].map((r) => r.name);
  return `${plural(count, "rule needs", "rules need")} work: ${names.join(", ")}.`;
}

function cardView(card: Card, title: string, today: TeamA, ask: boolean): CardView {
  return { title, label: card.label, note: card.note, today: today.both, after: card.after.both, borderline: card.borderline, ask };
}

/** The steps both choices share, ending at the card, then the chosen path's own; only the shared ones before a choice. `rounds`: the rounds to play, by file. */
export function beatsFor(replay: Replay, choice: ChoiceId | null, rounds: Record<string, BotRound> = {}): Beat[] {
  const chosen = choice ? replay.choices.find((c) => c.id === choice) : undefined;
  if (choice && !chosen) throw new Error(`no saved path for ${choice}`);
  const steps = [...replay.steps, ...(chosen?.steps ?? [])];
  const beats: Beat[] = [];
  const push = (beat: Omit<Beat, "ms">) => beats.push({ ...beat, ms: Math.max(dwell(beat), beat.round?.stepMs ?? 0) });
  let map = "";
  let changedFrom: string | undefined;
  let numbers: TeamA | undefined;
  let round = 0;
  const marksOn = (rows: RuleRow[], at: string) => {
    const marks = planMarks(rows, replay.maps[at].size_m);
    return marks.rules.length ? { marks } : {};
  };

  for (const [i, step] of steps.entries()) {
    const note = i === replay.steps.length && choice === "skip" ? ["You skipped round 2: X stays where it was drawn."] : [];
    const marked = (at: string): View => ({ kind: "ink", map: at, ...(changedFrom ? { before: changedFrom } : {}) });
    switch (step.kind) {
      case "photo":
        push({
          id: "photo",
          kind: step.kind,
          stage: 0,
          view: { kind: "photo" },
          eyebrow: "Photo",
          headline: "A map drawn on a whiteboard",
          lines: ["A phone photo with glare and half-erased notes. That is all Inkfield starts from."],
        });
        break;
      case "read_question":
        break; // told in the read step
      case "read": {
        map = step.map;
        const question = steps.find((s) => s.kind === "read_question");
        const lines = ["Code read the walls, cover, spawns A and B and the objective X into this ink model."];
        if (question?.kind === "read_question") {
          const about = question.letters.length ? `the ${question.letters.length === 1 ? "letter" : "letters"} ${listed(question.letters)}` : "one mark";
          lines.push(`Unsure about ${about}, it asked: “${question.text}” The answer: “${question.answer}”.`);
        }
        push({ id: "read", kind: step.kind, stage: 0, view: { kind: "ink", map }, eyebrow: "Read", headline: "Walls, cover, spawns A and B, objective X", lines });
        break;
      }
      case "check":
        map = step.map;
        push({
          id: "check",
          kind: step.kind,
          stage: 1,
          view: { kind: "ink", map },
          eyebrow: "Check",
          headline: `${plural(step.need_work, "rule needs", "rules need")} work`,
          lines: ["Map rules in plain words, checked by code."],
          rules: step.rules.filter((r) => !r.passed).map((r) => ({ id: r.id, name: r.name, kind: r.kind, explanation: r.explanation })),
          ...marksOn(step.rules, map),
        });
        break;
      case "playtest": {
        map = step.map;
        numbers = step.team_a;
        const round = step.watch ? rounds[step.watch] : undefined;
        push({
          id: "playtest",
          kind: step.kind,
          stage: 2,
          view: { kind: "ink", map },
          eyebrow: "Playtest",
          headline: step.verdict_text,
          lines: [`Bots played ${step.rounds_per_arrangement.toLocaleString("en")} rounds each way.`, step.bots.explanation],
          numbers: { now: step.team_a },
          ...(step.watch ? { watch: step.watch } : {}),
          // A round recorded on another map would walk the bots through its walls.
          ...(round && round.map === map ? { round: planRound(round) } : {}),
        });
        break;
      }
      case "fix_round": {
        round = step.round;
        const id = `round-${step.round}`;
        if (step.no_safe_change || !step.card) {
          push({
            id,
            kind: step.kind,
            stage: 3,
            view: marked(map),
            eyebrow: step.title,
            headline: "No safe change found in this round",
            lines: [
              ...note,
              step.text,
              `It tried ${plural(step.tried?.length ?? 0, "change", "changes")}; none made the map better without breaking a rule, so the round is skipped.`,
            ],
          });
          break;
        }
        if (step.answer === undefined) {
          // The card shows the map as it is: the change appears only after Approve.
          push({
            id,
            kind: step.kind,
            stage: 3,
            view: { kind: "ink", map },
            eyebrow: step.title,
            headline: "Your call",
            lines: [step.text, "Code validated this change and the bots tested it. Nothing on the map changes until you approve."],
            card: cardView(step.card, step.title, step.today, true),
            stop: true,
          });
          break;
        }
        if (step.answer === "approve" && step.card.map) {
          changedFrom = map;
          map = step.card.map;
        }
        push({
          id,
          kind: step.kind,
          stage: 3,
          view: marked(map),
          eyebrow: step.title,
          headline: step.card.label,
          lines: [
            ...note,
            step.text,
            step.answer === "approve" ? "The saved run approved this card; the change is marked on the model." : "The saved run skipped this card.",
          ],
          card: cardView(step.card, step.title, step.today, false),
        });
        break;
      }
      case "retest": {
        // Right after Approve on the card: the card's map is now the map, marked against the one before.
        const first = beats.at(-1)?.stop === true;
        if (first) {
          changedFrom = map;
          map = step.map;
        }
        push({
          id: `retest-${round}`,
          kind: step.kind,
          stage: 3,
          view: marked(step.map),
          eyebrow: "Bots re-test",
          headline: step.verdict_text,
          lines: [
            first ? "You approved. The change is marked on the model, and the bots played the new map again." : "The bots played the changed map again.",
            step.bots.explanation,
            needWork(step.rules, step.bots, step.need_work),
          ],
          numbers: { now: step.team_a, ...(numbers ? { before: numbers } : {}) },
          ...marksOn([...step.rules, step.bots], step.map),
        });
        numbers = step.team_a;
        changedFrom = undefined;
        break;
      }
      case "scene": {
        const final = chosen?.final;
        const theme = step.theme.charAt(0).toUpperCase() + step.theme.slice(1);
        const lines = [`Blender built the final map in the ${theme} theme. Drag to turn it.`];
        if (step.note) lines.push(step.note);
        if (final) {
          const names = final.failing_rules.map((r) => r.name).join(", ");
          lines.push(final.need_work ? `${plural(final.need_work, "rule still needs", "rules still need")} work: ${names}.` : "Every rule passes.");
        }
        push({
          id: "scene",
          kind: step.kind,
          stage: 4,
          view: { kind: "scene", map: step.map, glb: step.glb, sky: step.sky, theme: step.theme },
          eyebrow: `Scene · ${theme}`,
          headline: final?.verdict_text ?? theme,
          lines,
          ...(final ? { numbers: { now: final.team_a } } : {}),
        });
        break;
      }
    }
  }
  return beats;
}
