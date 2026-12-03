import { useState } from "react";
import { afterEach, beforeEach, vi } from "vitest";
import type { Check, Playtest, RuleResult, RunEvent } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { useRunResults } from "@/lib/use-run-results";
import { EditTakeover } from "./edit-takeover";
import { BotsPanel, MapPanel } from "./map-panel";

// The run view's map wiring alone: one fetch of the results for the plan and the bots, and the editor taking over.
export function RunMap({
  runId,
  events,
  baseUrl,
  onSaved,
  lockReason,
  picked,
  onPick,
}: {
  runId: string;
  events: readonly RunEvent[];
  baseUrl?: string;
  onSaved?: () => void;
  lockReason?: string | null;
  picked?: number | null;
  onPick?: (id: number) => void;
}) {
  const results = useRunResults(runId, events, baseUrl);
  const [editBase, setEditBase] = useState<number | null>(null);
  if (editBase !== null && results.layout.data) {
    return (
      <EditTakeover
        runId={runId}
        events={events}
        results={results}
        baseVersion={editBase}
        baseUrl={baseUrl}
        lockReason={lockReason}
        onClose={() => setEditBase(null)}
        onSaved={onSaved}
      />
    );
  }
  return (
    <>
      <MapPanel events={events} results={results} lockReason={lockReason} onEdit={setEditBase} picked={picked} onPick={onPick} />
      <BotsPanel events={events} results={results} />
    </>
  );
}

export const layoutV1: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [0, 0], b: [10, 0] }],
  covers: [{ points: [[20, 15], [24, 15], [24, 19], [20, 19]], height: "low" }],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};
export const layoutV2: Layout = { ...layoutV1, walls: [...layoutV1.walls, { a: [10, 0], b: [10, 8] }] };

export const rule = (id: number, over: Partial<RuleResult> = {}): RuleResult => ({
  id,
  name: `Name ${id}`,
  kind: "must",
  passed: false,
  value: 1,
  threshold: 0,
  unit: "m",
  explanation: `Explanation ${id}.`,
  location: [[30, 30]],
  ...over,
});
export const checkOf = (layout_version: number): Check => ({
  layout_version,
  passed: false,
  rules: [
    rule(2, { location: [[10, 40], [30, 40]] }),
    rule(4, { kind: "suggest", location: [[60, 40]] }),
    rule(1, { passed: true, location: [[5, 5]] }),
  ],
});

export const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });
export const finished = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });

// What the API answers right now; each test sets it.
export const api = {
  run: null as unknown,
  check: null as unknown,
  playtest: null as unknown,
  runStatus: 200,
  checkStatus: 200,
  playtestStatus: 200,
};
export const fetchMock = vi.fn(async (url: string) => {
  if (url.endsWith("/playtest")) return new Response(JSON.stringify(api.playtest), { status: api.playtestStatus });
  const isCheck = url.endsWith("/check");
  const status = isCheck ? api.checkStatus : api.runStatus;
  return new Response(JSON.stringify(isCheck ? api.check : api.run), { status });
});
export const side = (spawn: "spawn_a" | "spawn_b", rate: number, ci: [number, number]) => ({
  spawn,
  rounds: 600,
  a_wins: 300,
  b_wins: 300,
  draws: 0,
  a_win_rate: rate,
  a_win_ci95: ci,
  kills: 10,
  kills_near_x: 0.3,
  first_contact_s: 5,
  first_contact_rounds: 600,
  round_s: 30,
  endings: {},
});
export const playtestOf = (layout_version: number, fair = true): Playtest => ({
  layout_version,
  rounds: 600,
  normal: side("spawn_a", 0.52, [0.48, 0.56]),
  swapped: side("spawn_b", 0.49, [0.45, 0.53]),
  spawn_a_win_rate: 0.5,
  spawn_a_win_ci95: [0.47, 0.53],
  kills_near_x: 0.3,
  first_contact_s: 5,
  round_s: 30,
  kill_zones: { cell_m: 10, cols: 8, rows: 6, counts: [[0, 3, 0, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0, 0, 0]] },
  near_x_m: 10,
  batches: [{ seed: 0, rounds: 600 }],
  fair,
});
export const killCells = () => document.querySelectorAll('[data-kind="kill-zone"]');
export const played = [started("read"), finished("read"), finished("check"), finished("playtest")];
export const done: RunEvent[] = [...played, { event: "finished", data: { status: "done", cost_usd: 0 } }]; // only a finished run can be saved
export const runBody = (layout: Layout, versions: number[]) => ({
  id: "r1",
  layout,
  versions: versions.map((version) => ({ version, stage: "x", note: "" })),
});

function resetMapApi() {
  fetchMock.mockClear();
  api.runStatus = 200;
  api.checkStatus = 200;
  api.playtestStatus = 200;
  api.run = runBody(layoutV1, [1]);
  api.check = checkOf(1);
  api.playtest = playtestOf(1);
  vi.stubGlobal("fetch", fetchMock);
}

/** Fresh API answers and a stubbed fetch around each test of the file that calls it. */
export function setupMapApi() {
  beforeEach(resetMapApi);
  afterEach(() => vi.unstubAllGlobals());
}
