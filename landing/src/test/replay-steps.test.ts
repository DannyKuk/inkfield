import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { Replay, Step } from "../replay/data.ts";
import { createPlayer, type Clock, type PlayerState } from "../replay/player.ts";
import { beatsFor } from "../replay/steps.ts";

const replay = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../public/replay/whiteboard.json"), "utf8")) as Replay;
const ids = (choice: "approve" | "skip" | null) => beatsFor(replay, choice).map((b) => b.id);
const SHARED = ["photo", "read", "check", "playtest", "round-1", "round-2"];

// A clock the test moves by hand.
function fakeClock() {
  let now = 0;
  const due = new Map<number, { at: number; run: () => void }>();
  let next = 1;
  const clock: Clock = {
    set: (run, ms) => {
      due.set(next, { at: now + ms, run });
      return next++;
    },
    clear: (handle) => void due.delete(handle as number),
  };
  const tick = (ms: number) => {
    const end = now + ms;
    for (;;) {
      const [id, first] = [...due.entries()].sort((a, b) => a[1].at - b[1].at)[0] ?? [];
      if (!first || first.at > end) break;
      due.delete(id!);
      now = first.at;
      first.run();
    }
    now = end;
  };
  return { clock, tick, pending: () => due.size };
}

function play() {
  const { clock, tick, pending } = fakeClock();
  const seen: string[] = [];
  const player = createPlayer(replay, (s: PlayerState) => seen.push(s.beat.id), clock);
  player.setVisible(true);
  return { player, tick, seen, pending };
}

describe("replay steps", () => {
  it("shares the steps up to the round 2 card, the only stop", () => {
    expect(ids(null)).toEqual(SHARED);
    const beats = beatsFor(replay, null);
    expect(beats.filter((b) => b.stop).map((b) => b.id)).toEqual(["round-2"]);
    expect(beats.at(-1)?.card?.ask).toBe(true);
  });

  it("plays each choice's saved path to its own scene", () => {
    expect(ids("approve")).toEqual([...SHARED, "retest-2", "round-3", "retest-3", "scene"]);
    expect(ids("skip")).toEqual([...SHARED, "round-3", "retest-3", "round-4", "scene"]);
    expect(beatsFor(replay, "approve").at(-1)?.view).toMatchObject({ kind: "scene", glb: "approve-industrial.glb" });
    expect(beatsFor(replay, "skip").at(-1)?.view).toMatchObject({ kind: "scene", glb: "skip-industrial.glb" });
  });

  it("shows each step on the map its saved step names", () => {
    for (const choice of ["approve", "skip"] as const) {
      const steps: Step[] = [...replay.steps, ...replay.choices.find((c) => c.id === choice)!.steps].filter((s) => s.kind !== "read_question");
      const beats = beatsFor(replay, choice);
      expect(beats).toHaveLength(steps.length);
      beats.forEach((beat, i) => {
        const step = steps[i];
        expect(beat.kind).toBe(step.kind);
        if ("map" in step) expect(beat.view, beat.id).toMatchObject({ map: step.map });
        if (beat.view.kind !== "photo") expect(Object.keys(replay.maps)).toContain(beat.view.map);
      });
    }
  });

  it("keeps the card on the map as it is; the change shows after Approve, marked", () => {
    const card = beatsFor(replay, null).at(-1)!;
    expect(card.view).toEqual({ kind: "ink", map: "as_read" });
    const retest = beatsFor(replay, "approve")[SHARED.length];
    expect(retest.id).toBe("retest-2");
    expect(retest.view).toEqual({ kind: "ink", map: "approve_round2_move_x", before: "as_read" });
    expect(retest.headline).toBe("Fair (borderline)");
    expect(retest.numbers).toEqual({ now: { both: 52.5, normal: 51.8, swapped: 46.8 }, before: { both: 64.2, normal: 64.5, swapped: 36.2 } });
  });

  it("re-tests before the scene after Approve, and Skip goes on to round 3 without it", () => {
    const skip = beatsFor(replay, "skip");
    expect(skip[SHARED.length].id).toBe("round-3");
    expect(skip.some((b) => b.view.kind !== "photo" && b.view.map === "approve_round2_move_x")).toBe(false);
    expect(skip[SHARED.length].view).toEqual({ kind: "ink", map: "skip_round3_add_cover", before: "as_read" });
    expect(skip.at(-1)?.headline).toBe("Leans A");
    expect(skip.at(-1)?.numbers?.now.both).toBe(61);
  });

  it("uses the run's own words for the bots", () => {
    const playtest = beatsFor(replay, null).find((b) => b.id === "playtest")!;
    expect(playtest.headline).toBe("Leans A");
    expect(playtest.lines).toContain("Bots: leans A, 64.2%. Each side should win 45-55% of the bots' decided rounds.");
    expect(playtest.watch).toBe("bot-round.json");
  });

  it("tells the reader's question in the Read step with the letters it asked about, from the data", () => {
    const read = beatsFor(replay, null).find((b) => b.id === "read")!;
    expect(read.lines).toContain("Unsure about the letters A, B and X, it asked: “Does a wall touch any of these letters?” The answer: “Just the letter”.");
    const steps = replay.steps.map((s) => (s.kind === "read_question" ? { ...s, letters: ["Q", "Z"] } : s));
    const other = beatsFor({ ...replay, steps }, null).find((b) => b.id === "read")!;
    expect(other.lines.at(-1)).toMatch(/^Unsure about the letters Q and Z, it asked/);
  });
});

describe("replay player", () => {
  it("plays on its own and stops only at the round 2 card", () => {
    const { player, tick, seen, pending } = play();
    tick(10 * 60_000);
    expect(seen).toEqual(SHARED.slice(1));
    expect(player.state().beat.id).toBe("round-2");
    expect(pending()).toBe(0);
    player.next();
    expect(player.state().beat.id).toBe("round-2");
  });

  it.each([
    ["approve", ["retest-2", "round-3", "retest-3", "scene"]],
    ["skip", ["round-3", "retest-3", "round-4", "scene"]],
  ] as const)("plays %s to its scene and stays there", (choice, rest) => {
    const { player, tick, seen } = play();
    tick(10 * 60_000);
    player.choose(choice);
    tick(10 * 60_000);
    expect(seen).toEqual([...SHARED.slice(1), ...rest]);
    expect(player.state()).toMatchObject({ choice, done: true });
  });

  it("waits while off screen or paused", () => {
    const { player, tick, seen } = play();
    player.setVisible(false);
    tick(60_000);
    expect(seen).toEqual([]);
    player.setVisible(true);
    player.setPaused(true);
    tick(60_000);
    expect(player.state().beat.id).toBe("photo");
    player.setPaused(false);
    tick(60_000);
    expect(player.state().beat.id).not.toBe("photo");
  });

  it("starts over on Play again", () => {
    const { player, tick } = play();
    tick(10 * 60_000);
    player.choose("approve");
    tick(10 * 60_000);
    player.again();
    expect(player.state()).toMatchObject({ index: 0, choice: null, done: false });
    expect(player.state().beats.map((b) => b.id)).toEqual(SHARED);
    tick(10 * 60_000);
    expect(player.state().beat.id).toBe("round-2");
  });

  it("takes a choice only at the card, and only once", () => {
    const { player, tick } = play();
    player.choose("approve");
    expect(player.state().choice).toBeNull();
    tick(10 * 60_000);
    player.choose("skip");
    player.choose("approve");
    expect(player.state().choice).toBe("skip");
  });
});
