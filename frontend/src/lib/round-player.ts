import type { RoundFrames, RoundPick, SpawnSide } from "@/lib/api";

export const SPEEDS = [0.5, 1, 2, 4] as const;
export type Speed = (typeof SPEEDS)[number];

type Point = readonly [number, number];

/** Time of the last frame: where the timeline ends. */
export function duration(round: RoundFrames): number {
  return round.times[round.times.length - 1] ?? 0;
}

/** The last frame at or before `t` (0 before the first). */
export function frameAt(round: RoundFrames, t: number): number {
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

/** The bots at time `t`: positions eased between frames; a bot is dead from the frame it died in. */
export function snapshotAt(round: RoundFrames, t: number): Snapshot {
  const frame = frameAt(round, t);
  const next = Math.min(frame + 1, round.frames.length - 1);
  const span = round.times[next] - round.times[frame];
  const mix = span > 0 ? Math.min(1, Math.max(0, (t - round.times[frame]) / span)) : 0;
  const here = round.frames[frame];
  const there = round.frames[next];
  return {
    frame,
    positions: here.map(([x, y], i) => [x + (there[i][0] - x) * mix, y + (there[i][1] - y) * mix] as const),
    alive: round.bots.map((bot) => bot.died === null || frame < bot.died),
  };
}

export interface PlayerState {
  t: number;
  playing: boolean;
  speed: Speed;
}

export const start = (): PlayerState => ({ t: 0, playing: true, speed: 1 });

/** The state after `ms` of the clock: time runs at `speed`, and playing stops at the end. */
export function step(state: PlayerState, round: RoundFrames, ms: number): PlayerState {
  if (!state.playing) return state;
  const end = duration(round);
  const t = Math.min(end, state.t + (ms / 1000) * state.speed);
  return { ...state, t, playing: t < end };
}

/** Play or pause; play at the end starts the round again. */
export function toggle(state: PlayerState, round: RoundFrames): PlayerState {
  if (state.playing) return { ...state, playing: false };
  return { ...state, t: state.t >= duration(round) ? 0 : state.t, playing: true };
}

export const seek = (state: PlayerState, round: RoundFrames, t: number): PlayerState => ({
  ...state,
  t: Math.min(duration(round), Math.max(0, t)),
});

export const formatTime = (seconds: number): string => {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

const letter = (side: SpawnSide) => (side === "spawn_a" ? "A" : "B");

/** "A1" to "A5" and "B1" to "B5": a bot's name in its side's own order. */
export function botNames(round: RoundFrames): string[] {
  const seen = { spawn_a: 0, spawn_b: 0 };
  return round.bots.map((bot) => `${letter(bot.side)}${++seen[bot.side]}`);
}

export type LogKind = "contact" | "kill" | "end";

export interface LogLine {
  /** Seconds into the round. */
  t: number;
  kind: LogKind;
  /** The side the line is about: who killed, or who won. */
  side: SpawnSide | null;
  /** The bot names and roles in the sentence, in the order they occur. */
  text: string;
}

const other = (side: SpawnSide): SpawnSide => (side === "spawn_a" ? "spawn_b" : "spawn_a");

/** What happened, in order: the first shot, each kill with who shot it, and the end. */
export function roundLog(round: RoundFrames): LogLine[] {
  const names = botNames(round);
  const lines: LogLine[] = [];
  const first = round.shots[0];
  if (first) {
    const side = round.bots[first.shooter].side;
    lines.push({ t: round.times[first.frame], kind: "contact", side, text: `First contact: ${names[first.shooter]} fires on ${names[first.target]}` });
  }
  for (const kill of round.kills) {
    const victim = round.bots[kill.bot];
    // `by` is exact; without it, a hit of the death frame is the best guess.
    const by = kill.by ?? round.shots.find((s) => s.hit && s.target === kill.bot && s.frame === kill.frame)?.shooter;
    const t = round.times[kill.frame];
    lines.push({
      t,
      kind: "kill",
      side: other(victim.side),
      text: by !== undefined ? `${names[by]} takes out ${names[kill.bot]} (${victim.role})` : `${names[kill.bot]} (${victim.role}) goes down`,
    });
  }
  lines.push({ t: duration(round), kind: "end", side: round.winner, text: outcomeLine(round) });
  return lines.sort((a, b) => a.t - b.t || KIND_ORDER[a.kind] - KIND_ORDER[b.kind]);
}

const KIND_ORDER: Record<LogKind, number> = { contact: 0, kill: 1, end: 2 };

/** The lines up to time `t`, newest last. */
export const logUpTo = (log: LogLine[], t: number): LogLine[] => log.filter((line) => line.t <= t);

/** How the round ended, in a sentence. */
export function outcomeLine(round: RoundFrames): string {
  const at = formatTime(round.seconds);
  if (!round.winner) return `Nobody wins this one: time ran out at ${at}`;
  const side = letter(round.winner);
  if (round.how === "capture") return `${side} wins this one at ${at}: it held X`;
  if (round.how === "elimination") return `${side} wins this one at ${at}: the other side is out`;
  return `${side} wins this one at ${at}`;
}

export interface KillTick {
  /** 0 to 1 along the timeline. */
  share: number;
  /** The side that scored the kill. */
  side: SpawnSide;
}

export function killTicks(round: RoundFrames): KillTick[] {
  const end = duration(round) || 1;
  return round.kills.map((kill) => ({ share: round.times[kill.frame] / end, side: other(round.bots[kill.bot].side) }));
}

/** Seconds a sight line stays on screen after its shot, so a quick one can be seen. */
export const SIGHT_LINGER_S = 0.5;

/** The shots fired within the last moments before `t`. */
export function activeShots(round: RoundFrames, t: number): RoundFrames["shots"] {
  return round.shots.filter((shot) => {
    const at = round.times[shot.frame];
    return at <= t && t - at <= SIGHT_LINGER_S;
  });
}

/** Which way bot `i` faces at `t`, a unit vector on the plan: at its target while it shoots, else along its latest move; null if it never moves. */
export function facingAt(round: RoundFrames, i: number, t: number): Point | null {
  const now = snapshotAt(round, t);
  const unit = (dx: number, dy: number): Point | null => {
    const length = Math.hypot(dx, dy);
    return length > 1e-6 ? [dx / length, dy / length] : null;
  };
  const shot = activeShots(round, t).filter((s) => s.shooter === i).pop();
  if (shot) {
    const [from, to] = [now.positions[i], now.positions[shot.target]];
    const aim = unit(to[0] - from[0], to[1] - from[1]);
    if (aim) return aim;
  }
  const move = (k: number) => {
    const [a, b] = [round.frames[k - 1][i], round.frames[k][i]];
    return unit(b[0] - a[0], b[1] - a[1]);
  };
  const last = round.frames.length - 1;
  // The step it is on now, else the one before; before its first step, the first one it takes.
  for (let k = Math.min(now.frame + 1, last); k >= 1; k--) {
    const found = move(k);
    if (found) return found;
  }
  for (let k = now.frame + 2; k <= last; k++) {
    const found = move(k);
    if (found) return found;
  }
  return null;
}

/** The chip for a round to pick: its seed number, and the side that won. */
export function pickLabel(pick: RoundPick): string {
  const who = pick.winner ? `${letter(pick.winner)} won` : "draw";
  return `${seedOf(pick.id)} · ${who}`;
}

/** "Seed 3", or "Seed 3 swapped" for a round played with the sides swapped. */
export function seedOf(id: string): string {
  const [kind, number] = id.split("-");
  return `Seed ${number}${kind === "swapped" ? " swapped" : ""}`;
}
