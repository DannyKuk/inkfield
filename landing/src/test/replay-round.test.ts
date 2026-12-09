// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Object3D } from "three";
import { afterEach, describe, expect, it } from "vitest";
import type { BotRound, Point, Replay } from "../replay/data.ts";
import type { InkPalette } from "../replay/ink.ts";
import { createPanel, type Panel } from "../replay/panel.ts";
import { createPlayer } from "../replay/player.ts";
import {
  duration,
  keyMomentAt,
  outcomeLine,
  planRound,
  PLAY_MAX_S,
  PLAY_MIN_S,
  ROUND_LEAD_MS,
  roundTime,
  snapshotAt,
  standing,
  stepMsAt,
} from "../replay/round.ts";
import { buildRoundOverlay, PUCK_RADIUS_M, SPREAD_SPEED, spreadPucks } from "../replay/round-overlay.ts";
import { beatsFor } from "../replay/steps.ts";
import type { RoundFeed, Viewer } from "../replay/viewer.ts";
import { fakeClock } from "./clock.ts";

const read = <T>(name: string) => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../public/replay", name), "utf8")) as T;
const replay = read<Replay>("whiteboard.json");
const round = read<BotRound>("bot-round.json");
const rounds = { "bot-round.json": round };

const PALETTE: InkPalette = {
  paper: "#fbfcfd",
  side: "#d6d8ea",
  ink: "#1a1d3a",
  pencil: "#5f6779",
  change: "#c72c82",
  zone: "#a3329b",
  spawn_a: "#0369a1",
  spawn_b: "#c2410c",
  objective: "#047857",
  onMark: "#ffffff",
  must: "#c2181d",
  should: "#c97006",
};

/** A round with its times stretched to `seconds`. */
const lasting = (seconds: number): BotRound => ({ ...round, times: round.times.map((t) => (t / duration(round)) * seconds) });

describe("the saved bot round", () => {
  it("loads: a position per bot per frame, on the map it was played on", () => {
    const [width, height] = replay.maps[round.map].size_m;
    expect(round.map).toBe("as_read");
    expect(round.bots).toHaveLength(10);
    expect(round.frames).toHaveLength(round.times.length);
    expect(round.times.every((t, i) => i === 0 || t > round.times[i - 1])).toBe(true);
    for (const frame of round.frames) {
      expect(frame).toHaveLength(round.bots.length);
      for (const [x, y] of frame) {
        expect(x).toBeGreaterThanOrEqual(0);
        expect(x).toBeLessThanOrEqual(width);
        expect(y).toBeGreaterThanOrEqual(0);
        expect(y).toBeLessThanOrEqual(height);
      }
    }
    // Each side starts at its own spawn.
    const markers = replay.maps[round.map].markers;
    round.bots.forEach((bot, i) => {
      const [x, y] = round.frames[0][i];
      expect(Math.hypot(x - markers[bot.side][0], y - markers[bot.side][1]), `bot ${i}`).toBeLessThan(3);
    });
    for (const shot of round.shots) expect(round.frames[shot.frame]?.[shot.target]).toBeDefined();
    for (const kill of round.kills) expect(round.bots[kill.bot].died).toBe(kill.frame);
  });

  it("ends with the saved winner, named by team and spawn", () => {
    const end = duration(round);
    const left = standing(round, end);
    expect(round.how).toBe("elimination");
    expect(left[round.winner]).toBeGreaterThan(0);
    expect(left[round.winner === "spawn_a" ? "spawn_b" : "spawn_a"]).toBe(0);
    expect(snapshotAt(round, end).frame).toBe(round.frames.length - 1);
    // Team B stood at spawn A in this swapped round.
    expect([round.arrangement, round.team_at_spawn_a, round.winner, round.winner_team]).toEqual(["swapped", "B", "spawn_a", "B"]);
    expect(outcomeLine(round)).toBe("Team B, from spawn A, wins this one at 0:15: the other side is out.");
    expect(outcomeLine(round)).not.toMatch(/Team A wins/);
  });

  it("plays in 10 to 20 s, however long the round", () => {
    for (const r of [round, lasting(4), lasting(45)]) {
      const plan = planRound(r);
      const play = (plan.endMs - ROUND_LEAD_MS) / 1000;
      expect(play).toBeGreaterThanOrEqual(PLAY_MIN_S);
      expect(play).toBeLessThanOrEqual(PLAY_MAX_S);
      expect(roundTime(plan, plan.endMs)).toBeCloseTo(duration(r));
      expect(roundTime(plan, 0)).toBe(0);
      expect(stepMsAt(plan, duration(r))).toBeCloseTo(plan.endMs);
    }
    expect(planRound(round).speed).toBe(1);
  });

  it("jumps between key moments under reduced motion", () => {
    const firstKill = round.times[round.kills[0].frame];
    expect(keyMomentAt(round, 1)).toBe(0);
    expect(keyMomentAt(round, firstKill + 0.1)).toBe(firstKill);
    expect(keyMomentAt(round, 99)).toBe(duration(round));
  });
});

describe("the playtest step", () => {
  it("plays the round only once it has loaded, and lasts until it has played and can be read", () => {
    expect(beatsFor(replay, null).find((b) => b.id === "playtest")?.round).toBeUndefined();
    const beat = beatsFor(replay, null, rounds).find((b) => b.id === "playtest")!;
    expect(beat.round?.round).toBe(round);
    expect(beat.ms).toBe(beat.round!.stepMs);
    expect(beat.ms).toBeGreaterThan(beat.round!.endMs);
  });

  it("leaves out a round recorded on another map", () => {
    const beat = beatsFor(replay, null, { "bot-round.json": { ...round, map: "skip_round3_add_cover" } }).find((b) => b.id === "playtest")!;
    expect(beat.round).toBeUndefined();
  });

  function atPlaytest() {
    const { clock, tick } = fakeClock();
    const player = createPlayer(replay, () => undefined, clock, rounds);
    player.setVisible(true);
    while (player.state().beat.id !== "playtest") player.next();
    const plan = player.state().beat.round!;
    const t = () => roundTime(plan, player.elapsed());
    return { player, tick, plan, t };
  }

  it("holds the round while paused or off screen, and goes on from there", () => {
    const { player, tick, plan, t } = atPlaytest();
    tick(ROUND_LEAD_MS + 5_000);
    expect(t()).toBeCloseTo(5);
    player.setPaused(true);
    tick(60_000);
    expect(t()).toBeCloseTo(5);
    expect(player.state().beat.id).toBe("playtest");
    player.setPaused(false);
    player.setVisible(false);
    tick(60_000);
    expect(t()).toBeCloseTo(5);
    player.setVisible(true);
    tick(plan.stepMs - ROUND_LEAD_MS - 5_000 - 1);
    expect(player.state().beat.id).toBe("playtest");
    expect(t()).toBe(duration(round));
    tick(1);
    expect(player.state().beat.id).toBe("round-1");
  });

  it("stops the round on Next step, and starts it over on Play again", () => {
    const { player, tick, t } = atPlaytest();
    tick(ROUND_LEAD_MS + 8_000);
    player.next();
    expect(player.state().beat.round).toBeUndefined();
    player.again();
    while (player.state().beat.id !== "playtest") player.next();
    expect(t()).toBe(0);
    tick(ROUND_LEAD_MS + 1_000);
    expect(t()).toBeCloseTo(1);
  });
});

describe("the round in the panel", () => {
  let open: Panel | null = null;
  afterEach(() => {
    open?.dispose();
    open = null;
    document.body.replaceChildren();
  });

  function mount(withViewer: boolean) {
    const { clock, tick } = fakeClock();
    const fed: (RoundFeed | null)[] = [];
    const viewer: Viewer = {
      show: () => undefined,
      preload: () => undefined,
      setVisible: () => undefined,
      setReducedMotion: () => undefined,
      turn: () => undefined,
      repaint: () => undefined,
      watch: (feed) => void fed.push(feed),
      marks: () => undefined,
      dispose: () => undefined,
    };
    const root = document.createElement("div");
    document.body.append(root);
    open = createPanel(root, replay, { base: "replay/", createViewer: withViewer ? () => viewer : null, clock, rounds });
    const toPlaytest = () => {
      while (root.dataset.step !== "playtest") open!.player.next();
    };
    const line = () => root.querySelector(".replay-round-line")?.textContent;
    return { root, tick, fed, viewer, toPlaytest, line, panel: open };
  }

  it("plays the round on the model and tells it: bots left at each kill, then who won and how", () => {
    const { root, tick, fed, toPlaytest, line } = mount(true);
    expect(fed.filter(Boolean)).toHaveLength(0);
    toPlaytest();
    const feed = fed.at(-1)!;
    expect(feed.round).toBe(round);
    expect(root.textContent).toContain("sides swapped: team B starts at spawn A, team A at spawn B.");
    expect(root.textContent).toContain("Spawn A · team B");
    expect(line()).toBe("Spawn A has 5 bots left, spawn B has 5.");
    expect(root.querySelector(".replay-picture")?.getAttribute("aria-label")).toContain("Team B, from spawn A, wins this one");
    const firstKill = round.times[round.kills[0].frame];
    tick(ROUND_LEAD_MS + firstKill * 1000 + 50);
    expect(feed.time()).toBeCloseTo(firstKill + 0.05);
    expect(feed.moving()).toBe(true);
    expect(line()).toBe("Spawn A has 5 bots left, spawn B has 4.");
    tick((duration(round) - firstKill) * 1000);
    expect(root.dataset.step).toBe("playtest");
    expect(line()).toBe(outcomeLine(round));
    expect(root.dataset.round).toBe("ended");
    expect(root.querySelector("[aria-live]")?.textContent).toBe(outcomeLine(round));
  });

  it("freezes the round on Pause, and takes it off the model on Next step", () => {
    const { root, tick, fed, toPlaytest, panel } = mount(true);
    toPlaytest();
    tick(ROUND_LEAD_MS + 4_000);
    const feed = fed.at(-1)!;
    [...root.querySelectorAll("button")].find((b) => b.textContent === "Pause")!.click();
    expect(feed.moving()).toBe(false);
    tick(30_000);
    expect(feed.time()).toBeCloseTo(4);
    expect(root.dataset.step).toBe("playtest");
    panel.player.next();
    expect(fed.at(-1)).toBeNull();
    expect(root.dataset.round).toBeUndefined();
  });

  it("without WebGL still says how the round ended", () => {
    const { root, fed, toPlaytest, line } = mount(false);
    toPlaytest();
    expect(fed).toHaveLength(0);
    expect(line()).toBe(outcomeLine(round));
    expect(root.textContent).toContain("team B starts at spawn A");
  });
});

describe("the round on the ink model", () => {
  const named = (model: Object3D, name: string) => {
    const found: Object3D[] = [];
    model.traverse((node) => node.name === name && found.push(node));
    return found;
  };

  it("puts a puck per bot where the frames say, marks kills, and rings the winners at the end", () => {
    const overlay = buildRoundOverlay(round, PALETTE, replay.maps[round.map].markers.objective);
    const pucks = overlay.group.children.filter((c) => c.name.startsWith("bot_"));
    overlay.update(0);
    expect(pucks).toHaveLength(10);
    pucks.forEach((puck, i) => {
      expect(puck.name).toBe(`bot_${round.bots[i].side}`);
      // Bots on one spot are drawn side by side, near where the frame puts them.
      const [x, y] = round.frames[0][i];
      expect(Math.hypot(puck.position.x - x, puck.position.z - y), `bot ${i}`).toBeLessThan(PUCK_RADIUS_M * 3);
    });
    expect(named(overlay.group, "kill_mark").filter((m) => m.visible)).toHaveLength(0);
    overlay.update(duration(round));
    expect(pucks.filter((p) => p.visible)).toHaveLength(round.bots.filter((b) => b.died === null).length);
    expect(named(overlay.group, "kill_mark").filter((m) => m.visible)).toHaveLength(round.kills.length);
    expect(named(overlay.group, "end_mark")[0].visible).toBe(true);
  });

  it("draws every live bot apart, even where several stand on one spot", () => {
    for (const t of [0, 5, 9.2, 12, duration(round)]) {
      const now = snapshotAt(round, t);
      const drawn = spreadPucks(now.positions, now.alive);
      const live = drawn.filter((_, i) => now.alive[i]);
      for (const [n, a] of live.entries())
        for (const b of live.slice(n + 1)) expect(Math.hypot(a[0] - b[0], a[1] - b[1]), `at ${t}`).toBeGreaterThan(PUCK_RADIUS_M * 1.6);
    }
  });

  it("never makes a puck jump while the round plays: it slides into its spread place", () => {
    const overlay = buildRoundOverlay(round, PALETTE, replay.maps[round.map].markers.objective);
    const pucks = overlay.group.children.filter((c) => c.name.startsWith("bot_"));
    const dt = 1 / 60;
    let was: Point[] | null = null;
    for (let t = 0; t <= duration(round); t += dt) {
      overlay.update(t);
      const now = pucks.map((p): Point => [p.position.x, p.position.z]);
      const real = snapshotAt(round, t);
      if (was) {
        const before = snapshotAt(round, t - dt);
        now.forEach((at, i) => {
          if (!real.alive[i]) return;
          const own = Math.hypot(real.positions[i][0] - before.positions[i][0], real.positions[i][1] - before.positions[i][1]);
          expect(Math.hypot(at[0] - was![i][0], at[1] - was![i][1]) - own, `bot ${i} at ${t.toFixed(2)}`).toBeLessThanOrEqual(SPREAD_SPEED * dt + 1e-6);
        });
      }
      was = now;
    }
  });
});
