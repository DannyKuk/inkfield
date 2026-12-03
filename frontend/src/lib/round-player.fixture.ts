import type { RoundFrames, Rounds } from "@/lib/api";

/** Two bots a side, five frames a second apart; A1 shoots B1 in frame 2 and kills it in frame 3, B2 hits A2 at the end. */
export const ROUND: RoundFrames = {
  id: "normal-0",
  layout_version: 1,
  winner: "spawn_a",
  how: "elimination",
  seconds: 4,
  plans: { spawn_a: "rush", spawn_b: "default" },
  times: [0, 1, 2, 3, 4],
  bots: [
    { side: "spawn_a", role: "rush", died: null },
    { side: "spawn_a", role: "anchor", died: 4 },
    { side: "spawn_b", role: "rush", died: 3 },
    { side: "spawn_b", role: "flank", died: 4 },
  ],
  frames: [
    [[0, 0], [0, 10], [20, 0], [20, 10]],
    [[2, 0], [0, 10], [18, 0], [20, 10]],
    [[4, 0], [0, 10], [16, 0], [20, 10]],
    [[6, 0], [0, 10], [16, 0], [20, 10]],
    [[8, 0], [0, 10], [16, 0], [20, 10]],
  ],
  shots: [
    { frame: 2, shooter: 0, target: 2, hit: false },
    { frame: 3, shooter: 0, target: 2, hit: true },
    { frame: 3, shooter: 3, target: 1, hit: false },
    { frame: 4, shooter: 0, target: 3, hit: true },
    { frame: 4, shooter: 3, target: 1, hit: true },
  ],
  kills: [
    { frame: 3, bot: 2, pos: [16, 0] },
    { frame: 4, bot: 1, pos: [0, 10] },
    { frame: 4, bot: 3, pos: [20, 10] },
  ],
};

export const ROUNDS: Rounds = {
  layout_version: 1,
  rounds: [
    { id: "normal-0", winner: "spawn_a", how: "elimination", seconds: 4, kills: 3 },
    { id: "normal-1", winner: "spawn_b", how: "capture", seconds: 30.5, kills: 4 },
  ],
};
