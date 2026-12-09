import { expect, test } from "vitest";
import {
  SIGHT_LINGER_S,
  activeShots,
  botNames,
  duration,
  facingAt,
  formatTime,
  frameAt,
  killTicks,
  logUpTo,
  outcomeLine,
  pickLabel,
  roundLog,
  seek,
  snapshotAt,
  start,
  step,
  toggle,
} from "./round-player";
import { ROUND, ROUNDS } from "./round-player.fixture";

test("the frame at a time is the last one at or before it", () => {
  expect([-1, 0, 0.9, 1, 2.5, 4, 99].map((t) => frameAt(ROUND, t))).toEqual([0, 0, 0, 1, 2, 4, 4]);
});

test("positions ease between two frames, and a bot is dead from the frame it died in", () => {
  const half = snapshotAt(ROUND, 0.5);
  expect(half.frame).toBe(0);
  expect(half.positions[0]).toEqual([1, 0]);
  expect(half.positions[2]).toEqual([19, 0]);
  expect(snapshotAt(ROUND, 2.99).alive).toEqual([true, true, true, true]);
  expect(snapshotAt(ROUND, 3).alive).toEqual([true, true, false, true]);
  expect(snapshotAt(ROUND, 4).alive).toEqual([true, false, false, false]);
  expect(snapshotAt(ROUND, 4).positions[0]).toEqual([8, 0]); // no frame after the last
});

test("playing moves time at the chosen speed and stops at the end", () => {
  const playing = start();
  expect(step(playing, ROUND, 500).t).toBeCloseTo(0.5);
  expect(step({ ...playing, speed: 4 }, ROUND, 500).t).toBeCloseTo(2);
  expect(step({ ...playing, speed: 0.5 }, ROUND, 500).t).toBeCloseTo(0.25);
  const last = step({ ...playing, t: 3.9, speed: 4 }, ROUND, 500);
  expect(last).toMatchObject({ t: duration(ROUND), playing: false });
});

test("a paused player does not move", () => {
  const paused = { ...start(), playing: false, t: 1 };
  expect(step(paused, ROUND, 1000)).toBe(paused);
});

test("play at the end starts the round again, pause keeps the time", () => {
  const over = { ...start(), playing: false, t: 4 };
  expect(toggle(over, ROUND)).toMatchObject({ t: 0, playing: true });
  expect(toggle({ ...over, t: 2 }, ROUND)).toMatchObject({ t: 2, playing: true });
  expect(toggle({ ...start(), t: 2 }, ROUND)).toMatchObject({ t: 2, playing: false });
});

test("seeking stays on the timeline and keeps the state", () => {
  expect(seek(start(), ROUND, -3).t).toBe(0);
  expect(seek(start(), ROUND, 99).t).toBe(4);
  expect(seek({ ...start(), speed: 2, playing: false }, ROUND, 2)).toMatchObject({ t: 2, speed: 2, playing: false });
});

test("times read as minutes and seconds", () => {
  expect([0, 9.9, 59, 61, 600].map(formatTime)).toEqual(["0:00", "0:09", "0:59", "1:01", "10:00"]);
});

test("bots are named by side, in their own order", () => {
  expect(botNames(ROUND)).toEqual(["A1", "A2", "B1", "B2"]);
});

test("the log has first contact, each kill with who shot it, and the end, in order", () => {
  const log = roundLog(ROUND);
  expect(log.map((l) => [l.t, l.kind])).toEqual([
    [2, "contact"],
    [3, "kill"],
    [4, "kill"],
    [4, "kill"],
    [4, "end"],
  ]);
  expect(log[0].text).toBe("First contact: A1 fires on B1");
  expect(log[1]).toMatchObject({ side: "spawn_a", text: "A1 takes out B1 (rush)" });
  expect(log.map((l) => l.text)).toContain("B2 takes out A2 (anchor)");
  expect(log.at(-1)?.text).toBe("A wins this one at 0:04: the other side is out");
});

test("in crossfire the kill goes to the shooter whose hit landed in the death frame", () => {
  // A2 hit B1 a frame earlier; A1 landed the hit that killed it.
  const crossfire = { ...ROUND, shots: [{ frame: 2, shooter: 1, target: 2, hit: true }, ...ROUND.shots] };
  expect(roundLog(crossfire).find((l) => l.kind === "kill")?.text).toBe("A1 takes out B1 (rush)");
});

test("a kill's own `by` wins over any hit that shares its frame", () => {
  // Two hits on B1 land in the death frame once frames are sampled; `by` says which was lethal.
  const sampled = {
    ...ROUND,
    shots: [{ frame: 3, shooter: 1, target: 2, hit: true }, ...ROUND.shots],
    kills: ROUND.kills.map((k) => (k.bot === 2 ? { ...k, by: 0 } : k)),
  };
  expect(roundLog(sampled).find((l) => l.kind === "kill")?.text).toBe("A1 takes out B1 (rush)");
  const other = { ...sampled, kills: sampled.kills.map((k) => (k.bot === 2 ? { ...k, by: 1 } : k)) };
  expect(roundLog(other).find((l) => l.kind === "kill")?.text).toBe("A2 takes out B1 (rush)");
});

test("the log up to a time is what has happened by then", () => {
  const log = roundLog(ROUND);
  expect(logUpTo(log, 1.9)).toEqual([]);
  expect(logUpTo(log, 3).map((l) => l.kind)).toEqual(["contact", "kill"]);
});

test("a kill without a shot on record still has a line", () => {
  const lone = { ...ROUND, shots: [] };
  expect(roundLog(lone).find((l) => l.kind === "kill")?.text).toBe("B1 (rush) goes down");
});

test("kill ticks sit along the timeline, coloured for the side that scored", () => {
  expect(killTicks(ROUND)).toEqual([
    { share: 0.75, side: "spawn_a" },
    { share: 1, side: "spawn_b" },
    { share: 1, side: "spawn_a" },
  ]);
});

test("a sight line shows for a moment after its shot", () => {
  expect(activeShots(ROUND, 1.9)).toEqual([]);
  expect(activeShots(ROUND, 2).map((s) => s.frame)).toEqual([2]);
  expect(activeShots(ROUND, 3).map((s) => s.frame)).toEqual([3, 3]);
  expect(activeShots(ROUND, 2 + SIGHT_LINGER_S + 0.01)).toEqual([]);
});

test("the outcome is said in a sentence for every way a round ends", () => {
  expect(outcomeLine({ ...ROUND, winner: "spawn_b", how: "capture", seconds: 61 })).toBe("B wins this one at 1:01: it held X");
  expect(outcomeLine({ ...ROUND, winner: null, how: "timeout", seconds: 90 })).toBe("Nobody wins this one: time ran out at 1:30");
});

test("a round to pick is labelled with its seed and who won", () => {
  expect(ROUNDS.rounds.map(pickLabel)).toEqual(["Seed 0 · A won", "Seed 1 · B won"]);
  expect(pickLabel({ id: "swapped-4", winner: null, how: "timeout", seconds: 90, kills: 0 })).toBe("Seed 4 swapped · draw");
});

test("a bot faces along its move, keeps its last move when it stands, and faces its target while it shoots", () => {
  expect(facingAt(ROUND, 0, 0.5)).toEqual([1, 0]);
  // B1 walked left, then stood still from frame 2.
  expect(facingAt(ROUND, 2, 3.5)).toEqual([-1, 0]);
  // B2 never moves: it has no facing until it shoots A2, to its left.
  expect(facingAt(ROUND, 3, 1)).toBeNull();
  expect(facingAt(ROUND, 3, 3.2)).toEqual([-1, 0]);
  expect(facingAt(ROUND, 3, 3.2 + SIGHT_LINGER_S)).toBeNull();
});

test("before its first step a bot already faces the way it will go", () => {
  // A2 stands until frame 2, then steps down the plan (+y).
  const late = { ...ROUND, frames: ROUND.frames.map((frame, k) => frame.map((p, i) => (i === 1 ? ([0, k >= 3 ? 13 : 10] as [number, number]) : p))) };
  expect(facingAt(late, 1, 0.5)).toEqual([0, 1]);
});
