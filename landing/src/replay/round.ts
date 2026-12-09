// One recorded bot round, played back from its saved frames: positions, shots and the words; no rendering here.
import type { BotRound, Point } from "./data.ts";

type Side = BotRound["winner"];

/** The bots stand at their spawns this long before they move, in ms. */
export const ROUND_LEAD_MS = 1_500;
/** The finished round stays this long to be read, in ms. */
export const ROUND_HOLD_MS = 6_000;
/** A round plays in 10 to 20 s of the visitor's time, whatever its own length. */
export const PLAY_MIN_S = 10;
export const PLAY_MAX_S = 20;
/** Seconds a sight line stays after its shot, so a quick one can be seen. */
export const SIGHT_LINGER_S = 0.5;

/** How the step plays its round: when the bots move and how fast. */
export interface RoundPlan {
  round: BotRound;
  /** Round seconds per second of the visitor's time. */
  speed: number;
  /** ms from the step's start to the round's end. */
  endMs: number;
  /** ms the step lasts: the round plus time to read how it ended. */
  stepMs: number;
}

/** Time of the last frame: where the round ends. */
export const duration = (round: BotRound): number => round.times.at(-1) ?? 0;

export function planRound(round: BotRound): RoundPlan {
  const seconds = duration(round);
  const play = Math.min(PLAY_MAX_S, Math.max(PLAY_MIN_S, seconds));
  const speed = seconds > 0 ? seconds / play : 1;
  const endMs = ROUND_LEAD_MS + play * 1000;
  return { round, speed, endMs, stepMs: endMs + ROUND_HOLD_MS };
}

/** Seconds into the round after `ms` of the step has played. */
export function roundTime(plan: RoundPlan, ms: number): number {
  return Math.min(duration(plan.round), Math.max(0, ((ms - ROUND_LEAD_MS) / 1000) * plan.speed));
}

/** ms into the step at which the round reaches `t` seconds. */
export const stepMsAt = (plan: RoundPlan, t: number): number => ROUND_LEAD_MS + (t / plan.speed) * 1000;

/** The last frame at or before `t` (0 before the first). */
export function frameAt(round: BotRound, t: number): number {
  const times = round.times;
  let low = 0;
  let high = times.length - 1;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (times[mid] <= t) low = mid;
    else high = mid - 1;
  }
  return low;
}

export interface Snapshot {
  frame: number;
  /** Each bot's place at `t`, between its two frames. */
  positions: Point[];
  alive: boolean[];
}

/** The bots at `t`: eased between frames; a bot is dead from the frame it died in. */
export function snapshotAt(round: BotRound, t: number): Snapshot {
  const frame = frameAt(round, t);
  const next = Math.min(frame + 1, round.frames.length - 1);
  const span = round.times[next] - round.times[frame];
  const mix = span > 0 ? Math.min(1, Math.max(0, (t - round.times[frame]) / span)) : 0;
  const [here, there] = [round.frames[frame], round.frames[next]];
  return {
    frame,
    positions: here.map(([x, y], i): Point => [x + (there[i][0] - x) * mix, y + (there[i][1] - y) * mix]),
    alive: round.bots.map((bot) => bot.died === null || frame < bot.died),
  };
}

/** The shots fired within the last moments before `t`. */
export function activeShots(round: BotRound, t: number): BotRound["shots"] {
  return round.shots.filter((shot) => {
    const at = round.times[shot.frame];
    return at <= t && t - at <= SIGHT_LINGER_S;
  });
}

/** The moments worth a still picture: the start, first contact, each kill and the end, in seconds. */
export function keyMoments(round: BotRound): number[] {
  const first = round.shots[0];
  const times = [0, ...(first ? [round.times[first.frame]] : []), ...round.kills.map((k) => round.times[k.frame]), duration(round)];
  return [...new Set(times)].sort((a, b) => a - b);
}

/** The last key moment at or before `t`: under reduced motion the bots jump between these. */
export function keyMomentAt(round: BotRound, t: number): number {
  return keyMoments(round).filter((k) => k <= t).at(-1) ?? 0;
}

/** Bots still standing per spawn side at `t`. */
export function standing(round: BotRound, t: number): Record<Side, number> {
  const now = snapshotAt(round, t);
  const left = { spawn_a: 0, spawn_b: 0 };
  round.bots.forEach((bot, i) => now.alive[i] && left[bot.side]++);
  return left;
}

const letter = (side: Side) => (side === "spawn_a" ? "A" : "B");
const teamAt = (round: BotRound, side: Side) => (side === "spawn_a" ? round.team_at_spawn_a : round.team_at_spawn_b);

export const formatTime = (seconds: number): string => {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

/** Which team stood at which spawn in this round. */
export function setupLine(round: BotRound): string {
  return round.arrangement === "swapped"
    ? `One of those rounds, sides swapped: team ${round.team_at_spawn_a} starts at spawn A, team ${round.team_at_spawn_b} at spawn B.`
    : `One of those rounds, as drawn: team ${round.team_at_spawn_a} starts at spawn A, team ${round.team_at_spawn_b} at spawn B.`;
}

/** The side and team legend for each colour. */
export function sideLabel(round: BotRound, side: Side): string {
  return `Spawn ${letter(side)} · team ${teamAt(round, side)}`;
}

/** How the round ended, naming the team and the spawn it started from. */
export function outcomeLine(round: BotRound): string {
  const who = `Team ${round.winner_team}, from spawn ${letter(round.winner)},`;
  const at = formatTime(round.seconds);
  if (round.how === "capture") return `${who} wins this one at ${at}: it held X.`;
  if (round.how === "elimination") return `${who} wins this one at ${at}: the other side is out.`;
  return `${who} wins this one at ${at}.`;
}

/** The line under the round while it plays: bots left per spawn, then how it ended. */
export function progressLine(round: BotRound, t: number): string {
  if (t >= duration(round)) return outcomeLine(round);
  const left = standing(round, t);
  return `Spawn A has ${left.spawn_a} bots left, spawn B has ${left.spawn_b}.`;
}

/** The round in words, for the 3D view's text alternative. */
export function describeRound(round: BotRound): string {
  const per = (side: Side) => round.bots.filter((b) => b.side === side).length;
  const fallen = (side: Side) => round.kills.filter((k) => round.bots[k.bot].side === side).length;
  return (
    `One recorded bot round plays on it: ${per("spawn_a")} bots from spawn A (team ${round.team_at_spawn_a}) and ${per("spawn_b")} from spawn B (team ${round.team_at_spawn_b}). ` +
    `Spawn A loses ${fallen("spawn_a")}, spawn B loses ${fallen("spawn_b")}. ${outcomeLine(round)}`
  );
}
