import { ApiError, type Api, type LayoutCheck, type RunEvent } from "@/lib/api";
import { DEMO_ROOT, stepRun, type DemoIndex, type DemoPath, type DemoSketch } from "@/lib/demo";

/** What a demo run shows now: one step of one saved path. */
interface View {
  path: DemoPath;
  step: number;
  events: RunEvent[];
}

const views = new Map<string, View>();
const listeners = new Set<() => void>();
const NO_EVENTS: RunEvent[] = [];

/** Sets the step a run id shows; returns whether it changed. Call `announceDemoStep` after render. */
export function showDemoStep(runId: string, path: DemoPath, step: number): boolean {
  const now = views.get(runId);
  if (now && now.path === path && now.step === step) return false;
  views.set(runId, { path, step, events: path.events.slice(0, path.steps[step].cut) });
  return true;
}

export function announceDemoStep() {
  for (const listener of listeners) listener();
}

export function subscribeDemo(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The events a demo run has shown up to its step; one array per step, so it can be compared. */
export function demoEvents(runId: string): RunEvent[] {
  return views.get(runId)?.events ?? NO_EVENTS;
}

const json = <T>(url: string): Promise<T> =>
  fetch(url).then((response) => {
    if (!response.ok) throw new ApiError(response.status, "not_found", "the saved run could not be loaded");
    return response.json() as Promise<T>;
  });

let index: Promise<DemoIndex> | null = null;
const paths = new Map<string, Promise<DemoPath>>();

/** Drops the loaded files, so the next page asks again (for tests). */
export function forgetDemoFiles() {
  index = null;
  paths.clear();
  views.clear();
}

export function loadDemoIndex(): Promise<DemoIndex> {
  index ??= json<DemoIndex>(`${DEMO_ROOT}/index.json`).catch((error) => {
    index = null;
    throw error;
  });
  return index;
}

export function loadDemoPath(sketch: DemoSketch, choice: string): Promise<DemoPath> {
  const key = `${sketch.id}/${choice}`;
  let found = paths.get(key);
  if (!found) {
    found = json<DemoPath>(`${DEMO_ROOT}/${encodeURIComponent(sketch.id)}/${encodeURIComponent(choice)}.json`)
      .then((path) => ({ ...path, branch_round: sketch.branch_round }))
      .then(withCardLayouts);
    found.catch(() => paths.delete(key));
    paths.set(key, found);
  }
  return found;
}

// The 3D preview asks for a card's barriers with the card's own After object.
const cardBarriers = new WeakMap<object, LayoutCheck["barriers"]>();

function withCardLayouts(path: DemoPath): DemoPath {
  for (const event of path.events) {
    if (event.event !== "question") continue;
    const own = path.barriers[event.data.interrupt_id];
    for (const option of event.data.options) {
      const after = option.after;
      if (own?.[option.id] && after && typeof after === "object") cardBarriers.set(after, own[option.id]);
    }
  }
  return path;
}

const notReady = () => Promise.reject(new ApiError(404, "not_ready", "not there at this step"));
const refused = () => Promise.reject(new ApiError(403, "demo_read_only", "This is a demo: nothing is sent."));

function view(runId: string): View {
  const found = views.get(runId);
  if (!found) throw new ApiError(404, "run_not_found", "no saved run with this id");
  return found;
}

const at = <T>(runId: string, pick: (v: View) => T | undefined | null): Promise<T> => {
  try {
    const found = pick(view(runId));
    return found == null ? notReady() : Promise.resolve(found);
  } catch (error) {
    return Promise.reject(error);
  }
};

const step = (v: View) => v.path.steps[v.step];
const fileUrl = (v: View, name: string) =>
  `${DEMO_ROOT}/${encodeURIComponent(v.path.sketch)}/${encodeURIComponent(v.path.choice)}/${encodeURIComponent(name)}`;

/** The API the demo's pages read: saved files only, and every write refused without a request. */
export function demoApi(): Api {
  return {
    baseUrl: "",
    createRunFromImage: refused,
    createRunFromLayout: refused,
    getRun: (id) => at(id, (v) => stepRun(v.path, v.step)),
    getLayoutVersion: (id, version) => at(id, (v) => (version <= (step(v).version ?? 0) ? v.path.layouts[String(version)] : null)),
    answerRun: refused,
    saveLayout: refused,
    checkLayout: (layout) => {
      const barriers = cardBarriers.get(layout);
      return barriers ? Promise.resolve({ passed: true, rules: [], barriers }) : notReady();
    },
    getUsage: refused,
    eventsUrl: () => "",
    getCheck: (id) => at(id, (v) => (step(v).check ? v.path.checks[String(step(v).check)] : null)),
    getPlaytest: (id) => at(id, (v) => (step(v).playtest ? v.path.playtests[String(step(v).playtest)] : null)),
    getRounds: (id) => at(id, (v) => (step(v).playtest ? v.path.rounds[String(step(v).playtest)] : null)),
    getRoundFrames: (id, round) => at(id, (v) => v.path.frames[`${step(v).playtest}/${round}`]),
    sketchUrl: (id) => `${DEMO_ROOT}/${encodeURIComponent(views.get(id)?.path.sketch ?? id)}/sketch.png`,
    getLeftOut: (id) => at(id, (v) => v.path.left_out),
    getScene: (id) => at(id, (v) => (step(v).kind === "scene" ? v.path.scene : null)),
    sceneFileUrl: (id, theme, file) => {
      const found = views.get(id);
      return found && file === "glb" ? fileUrl(found, `${theme}.glb`) : "";
    },
  };
}
