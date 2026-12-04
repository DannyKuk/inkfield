"use client";

import { ChevronDown, ChevronUp, Download, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { FairnessBar, FairnessKey } from "@/components/fairness-bar";
import { Sheet } from "@/components/sheet";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { createApi, type RunEvent, type RunVersion, type Scene } from "@/lib/api";
import { currentCheck, currentScene } from "@/lib/map-2d";
import { deriveTimeline } from "@/lib/run-stages";
import {
  canOpen,
  stageButtonId,
  STAGE_PANEL_ID,
  checkFound,
  fixRoundLines,
  howItWorks,
  killWords,
  playtestFound,
  readFound,
  sceneFound,
  type DetailKey,
} from "@/lib/stage-details";
import { useDetailsMinimised } from "@/lib/use-details-minimised";
import { useRoundHistory } from "@/lib/use-round-history";
import { useReadLayout, type RunResults } from "@/lib/use-run-results";
import { themeLabel } from "@/lib/scene-view";

const NAME: Record<DetailKey, string> = {
  read: "Read",
  check: "Check",
  playtest: "Playtest",
  fix: "Fix rounds",
  scene: "Scene",
};

function Label({ children }: { children: React.ReactNode }) {
  return <h3 className="font-mono text-[0.6875rem] font-semibold tracking-wider text-muted-foreground uppercase">{children}</h3>;
}

function Fold({ summary, children }: { summary: string; children: React.ReactNode }) {
  return (
    <details className="group border-t border-dashed pt-2 text-sm">
      <summary className="cursor-pointer rounded-sm py-0.5 font-medium outline-none select-none focus-visible:outline-2 focus-visible:outline-ring">
        {summary}
      </summary>
      <div className="pt-2">{children}</div>
    </details>
  );
}

function Stat({ value, label }: { value: React.ReactNode; label: string }) {
  return (
    <div className="flex min-w-16 flex-col border bg-background px-2.5 py-1.5">
      <span className="font-heading text-xl leading-tight font-bold tabular-nums">{value}</span>
      <span className="text-xs text-muted-foreground">{label}</span>
    </div>
  );
}

function Wait({ children = "Loading what it found…" }: { children?: string }) {
  return (
    <div role="status" className="flex flex-col gap-2">
      <p className="text-sm text-muted-foreground">{children}</p>
      <Skeleton className="h-3 w-full" />
      <Skeleton className="h-3 w-3/5" />
    </div>
  );
}

function Trouble({ title, text, onRetry }: { title: string; text: string; onRetry?: () => void }) {
  return (
    <Alert variant="destructive">
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
        <span>{text}</span>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

// Results are judged against the map's versions, so they wait for the layout too.
function LayoutWait({ layout }: { layout: RunResults["layout"] }) {
  return layout.failed ? (
    <Trouble title="The map couldn't be loaded" text="Check the connection and try again." onRetry={layout.retry} />
  ) : (
    <Wait />
  );
}

// The note under a result made for another map version than the newest.
const Stale = ({ version }: { version: number }) => (
  <p className="text-xs text-muted-foreground">These are for map v{version}; the map has changed since.</p>
);

function ReadFound({ runId, events }: { runId: string; events: readonly RunEvent[] }) {
  const read = useReadLayout(runId, events);
  const found = useMemo(() => (read.data ? readFound(read.data, events) : null), [read.data, events]);
  if (!found) {
    return read.failed ? (
      <Trouble title="The map couldn't be loaded" text="Check the connection and try again." onRetry={read.retry} />
    ) : (
      <Wait />
    );
  }
  const covers = found.fullCovers + found.lowCovers;
  return (
    <>
      <div className="flex flex-wrap gap-2">
        <Stat value={found.walls} label={found.walls === 1 ? "wall" : "walls"} />
        <Stat value={covers} label={covers === 1 ? "cover" : "covers"} />
        <Stat value={found.marks.join(" ")} label="one of each" />
      </div>
      {covers > 0 && (
        <p className="text-sm text-muted-foreground">
          {found.fullCovers} full-height, {found.lowCovers} low.
        </p>
      )}
      {found.questions.length === 0 ? (
        <p className="text-sm">
          <span className="font-semibold">No questions asked:</span> every wall, cover and letter was clear.
        </p>
      ) : (
        <div className="flex flex-col gap-1 text-sm">
          <p className="font-semibold">
            {found.questions.length === 1 ? "1 question asked" : `${found.questions.length} questions asked`}
          </p>
          <ul className="list-disc pl-4 text-muted-foreground">
            {found.questions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function CheckFound({ results }: { results: RunResults }) {
  const { check, layout } = results;
  if (!check.data) {
    return check.failed ? (
      <Trouble title="The rules couldn't be loaded" text="Check the connection and try again." onRetry={check.retry} />
    ) : (
      <Wait />
    );
  }
  if (!layout.data) return <LayoutWait layout={layout} />;
  const found = checkFound(check.data, layout.data.versions);
  return (
    <>
      <p className="text-sm font-semibold">{found.headline}</p>
      {!found.current && <Stale version={found.version} />}
      {found.failing.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {found.failing.map((rule) => (
            <li key={rule.id} className="flex flex-col gap-0.5 border border-dashed px-2 py-1.5 text-sm">
              <span className="flex flex-wrap items-center gap-1.5 font-semibold">
                <span className="sr-only">Rule </span>
                <span className="font-mono text-xs font-medium text-muted-foreground">{rule.id}</span>
                <span className="sr-only">:</span> {rule.name}
                <Badge variant={rule.kind === "must" ? "destructive" : "should"} className="font-mono text-[0.625rem] uppercase">
                  {rule.kind}
                </Badge>
              </span>
              <span className="text-muted-foreground">{rule.explanation}</span>
            </li>
          ))}
        </ul>
      )}
      {found.passing.length > 0 && (
        <Fold summary={found.failing.length ? `The ${found.passing.length} that pass` : `The ${found.passing.length} rules`}>
          <ul className="flex flex-col gap-1 text-sm">
            {found.passing.map((rule) => (
              <li key={rule.id}>
                <span className="font-mono text-xs text-muted-foreground">
                  <span className="sr-only">Rule </span>
                  {rule.id}
                  <span className="sr-only">:</span>
                </span>{" "}
                {rule.name}
              </li>
            ))}
          </ul>
        </Fold>
      )}
    </>
  );
}

function PlaytestFound({ results, watch }: { results: RunResults; watch?: React.ReactNode }) {
  const { playtest, layout } = results;
  if (!playtest.data) {
    return playtest.failed ? (
      <Trouble title="The bot results couldn't be loaded" text="Check the connection and try again." onRetry={playtest.retry} />
    ) : (
      <Wait />
    );
  }
  if (!layout.data) return <LayoutWait layout={layout} />;
  const data = playtest.data;
  const found = playtestFound(data, layout.data.versions);
  const kills = killWords(data.kill_zones, layout.data.layout.markers, data.kills_near_x, data.near_x_m);
  return (
    <>
      <p className="text-sm">
        <span className="font-semibold">{found.verdict}</span> Each side played {found.roundsEach} rounds ({found.roundsAll} in all).
      </p>
      {!found.current && <Stale version={found.version} />}
      <div className="flex flex-col gap-2.5">
        <FairnessBar label="Team A wins" rate={data.normal.a_win_rate} interval={data.normal.a_win_ci95} borderline={data.normal.borderline} />
        <FairnessBar label="Sides swapped" rate={data.swapped.a_win_rate} interval={data.swapped.a_win_ci95} borderline={data.swapped.borderline} />
        <FairnessKey rounds={found.roundsEach} />
      </div>
      <Fold summary="Where the kills happen">
        <ul className="flex flex-col gap-1 text-sm">
          <li>{kills.where ?? "No kills were recorded."}</li>
          {kills.nearX && <li>{kills.nearX}</li>}
          {kills.hotspot && <li>{kills.hotspot}</li>}
          <li className="text-xs text-muted-foreground">Turn on Kill zones in the Plan to see them on the map.</li>
        </ul>
      </Fold>
      <Fold summary="How long rounds take">
        <p className="text-sm">
          A round lasts about {found.roundLength}.
          {found.firstContact ? ` The bots first meet after about ${found.firstContact}.` : ""}
        </p>
      </Fold>
      {/* The spot for Watch a round. */}
      {watch}
    </>
  );
}

function FixFound({ runId, events, results, note }: { runId: string; events: readonly RunEvent[]; results: RunResults; note: string }) {
  const history = useRoundHistory(runId, events);
  const lines = useMemo(() => fixRoundLines(history.entries, events), [history.entries, events]);
  const versions = results.layout.data?.versions;
  const check = versions ? currentCheck(results.check.data, versions) : null;
  const failing = check?.rules.filter((r) => !r.passed) ?? [];
  if (history.failed) {
    return <Trouble title="The rounds couldn't be loaded" text="Check the connection and try again." onRetry={history.retry} />;
  }
  return (
    <>
      <p className="text-sm font-semibold">{note}</p>
      {lines.length === 0 &&
        (history.loaded ? <p className="text-sm text-muted-foreground">No round was approved.</p> : <Wait>Loading the rounds…</Wait>)}
      <ol className="flex flex-col">
        {lines.map((line) => (
          <li key={line.key} className="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-x-3 border-t border-dashed py-2 first:border-t-0 first:pt-0 text-sm">
            <span className="font-mono text-[0.6875rem] font-semibold tracking-wider text-muted-foreground uppercase">
              {line.round}
            </span>
            <span className="flex flex-col gap-0.5">
              <span className="font-semibold">
                {line.kind && <span className="font-normal text-muted-foreground">{line.kind}: </span>}
                {line.choice}
              </span>
              {line.why && <span className="text-muted-foreground">Why: {line.why}</span>}
              {line.about && <span className="text-muted-foreground">{line.about}</span>}
              {line.detail && (
                <details className="text-xs text-muted-foreground">
                  <summary className="cursor-pointer rounded-sm outline-none focus-visible:outline-2 focus-visible:outline-ring">What the round was about</summary>
                  <p className="pt-1">{line.detail}</p>
                </details>
              )}
              {(line.cost !== null || line.fixes.length > 0) && (
                <span className="text-xs text-muted-foreground">
                  {line.cost !== null && `Change cost ${line.cost}`}
                  {line.cost !== null && line.fixes.length > 0 && ". "}
                  {line.fixes.length > 0 && `Fixes ${line.fixes.length === 1 ? "rule" : "rules"} ${line.fixes.join(", ")}`}
                </span>
              )}
            </span>
          </li>
        ))}
      </ol>
      <Fold summary="Rules still failing at the end">
        {failing.length === 0 ? (
          <p className="text-sm">
            {check
              ? "None. Every rule of the check holds."
              : results.layout.failed
                ? "The newest rule results couldn't be loaded."
                : "The newest rule results are not in yet."}
          </p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {failing.map((rule) => (
              <li key={rule.id}>
                <span className="font-mono text-xs text-muted-foreground">
                  <span className="sr-only">Rule </span>
                  {rule.id}
                  <span className="sr-only">:</span>
                </span>{" "}
                {rule.name}
              </li>
            ))}
          </ul>
        )}
      </Fold>
    </>
  );
}

// The scene is not in the run's results, so it is asked for once when its panel opens.
function useSceneFor(runId: string, versions: readonly RunVersion[]) {
  const [state, setState] = useState<{ runId: string; scene: Scene | null } | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let stale = false;
    createApi()
      .getScene(runId)
      .then(
        (scene) => !stale && setState({ runId, scene }),
        () => !stale && setState("failed"),
      );
    return () => {
      stale = true;
    };
  }, [runId, attempt]);
  const scene = state && state !== "failed" && state.runId === runId ? currentScene(state.scene, versions) : undefined;
  return {
    scene,
    failed: state === "failed",
    retry: () => {
      setState(null);
      setAttempt((n) => n + 1);
    },
  };
}

function SceneFound({ runId, results }: { runId: string; results: RunResults }) {
  const { layout } = results;
  const versions = layout.data?.versions ?? [];
  const { scene, failed, retry } = useSceneFor(runId, versions);
  const [saveError, setSaveError] = useState(false);
  if (failed) return <Trouble title="The scene couldn't be loaded" text="Check the connection and try again." onRetry={retry} />;
  if (!layout.data && layout.failed) return <LayoutWait layout={layout} />;
  // Without the layout the scene can't be judged against the newest map yet.
  if (scene === undefined || !layout.data) return <Wait>Loading the scene…</Wait>;
  if (scene === null) return <p className="text-sm">The 3D map is for an earlier version of the map.</p>;
  const found = sceneFound(scene, versions);

  // The API is on another origin, where a plain link can't set the file name.
  async function download(theme: string) {
    setSaveError(false);
    try {
      const response = await fetch(createApi().sceneFileUrl(runId, theme, "glb"));
      if (!response.ok) throw new Error(String(response.status));
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `${runId}-${theme}.glb`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setSaveError(true);
    }
  }

  return (
    <>
      <p className="text-sm">
        <span className="font-semibold">Built from map v{found.version}.</span> Themes: {found.themes.join(", ")} ({found.first} shows first).
      </p>
      {found.note && <p className="text-sm text-muted-foreground">{found.note}</p>}
      <div className="flex flex-wrap gap-2">
        {scene.themes.map((t) => (
          <Button key={t.name} size="sm" variant="outline" onClick={() => download(t.name)}>
            <Download data-icon="inline-start" />
            Download {themeLabel(t.name)} .glb
          </Button>
        ))}
      </div>
      {saveError && (
        <p role="alert" className="text-sm text-destructive">
          {"The .glb couldn't be downloaded. Try again."}
        </p>
      )}
    </>
  );
}

function Skipped({ stage }: { stage: DetailKey }) {
  return (
    <p className="text-sm">
      {stage === "read"
        ? "Not needed: you drew this map, so there was no sketch to read."
        : "Not needed: the map met the goal, so no change was proposed."}
    </p>
  );
}

/**
 * The panel under the stage strip for one finished stage: two lines on how it works, and what it found on this map.
 * It closes by itself when the stage is no longer finished (it runs again after a fix).
 */
export function StageDetails({
  runId,
  events,
  results,
  open,
  onClose,
  watchRound,
}: {
  runId: string;
  events: readonly RunEvent[];
  results: RunResults;
  /** The stage whose panel is open, or null. */
  open: string | null;
  onClose: () => void;
  /** The spot in the Playtest panel for Watch a round. */
  watchRound?: React.ReactNode;
}) {
  const timeline = useMemo(() => deriveTimeline(events), [events]);
  const stage = timeline.stages.find((s) => s.key === open);
  const key = stage?.key as DetailKey | undefined;
  const openable = !!stage && canOpen(stage.status);
  const focusInside = useRef(false);
  const [minimised, setMinimised] = useDetailsMinimised(runId);

  // A stage that runs again takes its panel with it for good: clear the choice, and keep focus in the strip.
  const stale = !!open && !openable;
  useEffect(() => {
    if (!stale) return;
    if (focusInside.current) document.querySelector<HTMLElement>('nav[aria-label="Stages"] button')?.focus();
    focusInside.current = false;
    onClose();
  }, [stale, onClose]);

  function close() {
    onClose();
    // Back to the stage that opened it.
    if (open) document.getElementById(stageButtonId(open))?.focus();
  }

  if (!stage || !key || !openable) return null;
  const skipped = stage.status === "skipped";

  let found: React.ReactNode;
  if (skipped) found = <Skipped stage={key} />;
  else if (key === "read") found = <ReadFound runId={runId} events={events} />;
  else if (key === "check") found = <CheckFound results={results} />;
  else if (key === "playtest") found = <PlaytestFound results={results} watch={watchRound} />;
  else if (key === "fix") found = <FixFound runId={runId} events={events} results={results} note={stage.note} />;
  else found = <SceneFound runId={runId} results={results} />;

  const ruleCount = results.check.data?.rules.length;
  return (
    // At the wide layout the panel floats under the strip without pushing the sheets down.
    <div className="relative z-20 w-full max-w-2xl wide:h-0">
      <div
        id={STAGE_PANEL_ID}
        onFocus={() => (focusInside.current = true)}
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget)) focusInside.current = false;
        }}
        onKeyDown={(e) => e.key === "Escape" && close()}
        className="mx-auto w-full max-w-2xl wide:absolute wide:top-0 wide:left-1/2 wide:w-2xl wide:max-w-[calc(100vw-2rem)] wide:max-h-[calc(100dvh-14rem)] wide:-translate-x-1/2 wide:overflow-y-auto"
      >
        <Sheet
          title={NAME[key]}
          label={`${NAME[key]} details`}
          actions={
            <>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={`${minimised ? "Open" : "Minimise"} ${NAME[key]} details`}
                aria-expanded={!minimised}
                onClick={() => setMinimised(!minimised)}
              >
                {minimised ? <ChevronDown /> : <ChevronUp />}
              </Button>
              <Button variant="ghost" size="icon-sm" aria-label={`Close ${NAME[key]} details`} onClick={close}>
                <X />
              </Button>
            </>
          }
        >
          <div className="@container" hidden={minimised}>
            <div className="grid gap-4 p-3.5 @xl:grid-cols-2">
              <section aria-label="How it works" className="flex flex-col gap-1.5">
                <Label>How it works</Label>
                <p className="text-sm">{howItWorks(key, ruleCount)}</p>
              </section>
              <section aria-label="What it found on this map" className="flex flex-col gap-2">
                <Label>What it found on this map</Label>
                {found}
              </section>
            </div>
          </div>
        </Sheet>
      </div>
    </div>
  );
}
