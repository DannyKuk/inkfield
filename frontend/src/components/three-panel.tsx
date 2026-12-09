"use client";

import { TriangleAlert } from "lucide-react";
import dynamic from "next/dynamic";
import { Component, useEffect, useMemo, useState, type ReactNode } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { createApi, type RunEvent, type Scene } from "@/lib/api";
import { modelLayout, type ModelPreview } from "@/lib/card-preview";
import { removedPieces } from "@/lib/fix-round";
import { currentCheck, currentPlaytest, currentScene } from "@/lib/map-2d";
import { deriveTimeline } from "@/lib/run-stages";
import { usePreviewBarriers } from "@/lib/use-preview-barriers";
import { useRunResults } from "@/lib/use-run-results";

// three.js needs the browser (WebGL, window), so the viewer is never rendered on the server.
const ThreeViewer = dynamic(() => import("@/components/three-viewer"), {
  ssr: false,
  loading: () => <Table />,
});

// If WebGL can't start (or the viewer code fails to load), the Canvas throws while rendering.
// Catch it here so only this panel shows a message and the rest of the page keeps working.
class SceneErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return <Table role="alert">3D view unavailable. Your browser may not support WebGL.</Table>;
    }
    return this.props.children;
  }
}

/** The empty drafting table, with an optional note on a paper chip. */
function Table({ children, role }: { children?: ReactNode; role?: "alert" }) {
  return (
    <div role={role} className="flex h-full items-center justify-center bg-background bg-graph p-6 text-center">
      {children && (
        <div className="flex flex-col items-center gap-2 rounded-sm border border-foreground bg-card px-3 py-2 text-sm text-foreground shadow-sheet-sm">
          {children}
        </div>
      )}
    </div>
  );
}

type SceneFetch = { runId: string; scene: Scene | null } | { runId: string; failed: true } | null;

// The built scene of a run, fetched once the scene stage is done; `retry` asks again.
function useScene(runId: string, ready: boolean) {
  const [result, setResult] = useState<SceneFetch>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!ready) return;
    let stale = false;
    // The run says which layout version is the newest; a scene of an older one is not shown.
    const api = createApi();
    Promise.all([api.getScene(runId), api.getRun(runId)])
      .then(
        ([scene, run]) => !stale && setResult({ runId, scene: currentScene(scene, run.versions ?? []) }),
        () => !stale && setResult({ runId, failed: true }),
      );
    return () => {
      stale = true;
    };
  }, [runId, ready, attempt]);

  const mine = ready && result?.runId === runId ? result : null;
  return {
    scene: mine && "scene" in mine ? mine.scene : undefined,
    failed: !!mine && "failed" in mine,
    retry: () => {
      setResult(null);
      setAttempt((n) => n + 1);
    },
  };
}

const SHEET = "w-full max-w-sm border border-foreground bg-card p-3 text-left text-sm shadow-sheet";

/** The 3D map of a run: the ink model from the layout once the map is read, the themed scenes once built. */
export function ThreePanel({
  runId,
  events,
  pickedRule = null,
  onPickRule,
  preview = null,
}: {
  runId: string;
  events: readonly RunEvent[];
  /** The rule picked in the rules sheet; a click on a note in the model picks it there. */
  pickedRule?: number | null;
  onPickRule?: (id: number) => void;
  /** A fix card's After layout to show on the ink model instead of the map as it is. */
  preview?: ModelPreview | null;
}) {
  const timeline = deriveTimeline(events);
  const stage = timeline.stages.find((s) => s.key === "scene")?.status;
  const fetched = useScene(runId, stage === "done");
  const { failed, retry } = fetched;
  const results = useRunResults(runId, events);
  const layout = results.layout.data?.layout ?? null;
  const versions = results.layout.data?.versions ?? [];
  const playtest = currentPlaytest(results.playtest.data, versions);
  const check = currentCheck(results.check.data, versions);
  const barriers = check?.barriers ?? null;
  const shownBarriers = usePreviewBarriers(preview?.layout ?? null, barriers);
  // The layout can move on (an edit) after the scene was fetched; an older scene is not shown then.
  // Only versions just fetched can say so: a pending or failed refresh may still hold older ones.
  const settled = !results.layout.loading && !results.layout.failed;
  const scene = fetched.scene && settled && versions.length ? currentScene(fetched.scene, versions) : fetched.scene;
  const removed = useMemo(() => (preview?.before ? removedPieces(preview.before, preview.layout, preview.actions) : null), [preview]);
  const questions = events.filter((e) => e.event === "question").length;
  // The bots' rounds play on the finished map only: the scene and the playtest both of the newest version.
  const watchVersion = !preview && scene && playtest?.layout_version === scene.layout_version ? scene.layout_version : null;

  let notice: ReactNode = null;
  if (stage === "running") {
    notice = (
      <div role="status" className={SHEET}>
        <p className="font-heading font-semibold">Building the 3D scene…</p>
        <p className="mt-1 text-muted-foreground">
          The themed scenes take about a minute. The ink model stays usable meanwhile.
        </p>
        <Progress value={null} className="mt-2" aria-label="Building the 3D scene" />
      </div>
    );
  } else if (stage === "failed") {
    notice = (
      <Alert variant="destructive" className="max-w-sm">
        <TriangleAlert />
        <AlertTitle>{"The 3D scene couldn't be built"}</AlertTitle>
        <AlertDescription>
          {timeline.error?.stage === "scene" && <p>{timeline.error.message}</p>}
          <p>The ink model and the 2D map still work.</p>
        </AlertDescription>
      </Alert>
    );
  } else if (stage === "done" && failed) {
    notice = (
      <Alert variant="destructive" className="max-w-sm">
        <TriangleAlert />
        <AlertTitle>{"The themed scenes didn't load"}</AlertTitle>
        <AlertDescription>
          <Button size="sm" variant="outline" onClick={retry}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else if (stage === "done" && scene === null) {
    notice = (
      <Alert variant="warning" className="max-w-sm">
        <TriangleAlert />
        <AlertTitle>The themed scenes are for an earlier version of the map.</AlertTitle>
        <AlertDescription>The ink model shows the newest one.</AlertDescription>
      </Alert>
    );
  }

  const refresh = results.layout.failed && (
    <Alert variant="destructive" className="max-w-sm">
      <TriangleAlert />
      <AlertTitle>{"The map couldn't be refreshed"}</AlertTitle>
      <AlertDescription>
        <p>The model shown may be out of date.</p>
        <Button size="sm" variant="outline" onClick={results.layout.retry}>
          Try again
        </Button>
      </AlertDescription>
    </Alert>
  );

  const body =
    layout || scene ? (
      <SceneErrorBoundary>
        <ThreeViewer
          runId={runId}
          scene={scene ?? null}
          layout={modelLayout(layout, preview)}
          // The rule notes and kill zones belong to the map as it is, not to the change; the barriers follow it.
          barriers={shownBarriers}
          rules={preview ? null : (check?.rules ?? null)}
          pickedRule={pickedRule}
          onPickRule={onPickRule}
          killZones={preview ? null : (playtest?.kill_zones ?? null)}
          removed={removed}
          notice={
            <>
              {preview && (
                <p role="status" className="border border-foreground bg-card px-2 py-1 text-sm shadow-sheet-sm">
                  After: {preview.label}
                </p>
              )}
              {refresh}
              {notice}
            </>
          }
          interrupt={questions}
          watchVersion={watchVersion}
        />
      </SceneErrorBoundary>
    ) : (
      <Table>
        {results.layout.failed ? (
          <>
            <p>{"The map couldn't be loaded."}</p>
            <Button size="sm" variant="outline" onClick={results.layout.retry}>
              Try again
            </Button>
          </>
        ) : (
          <p>The model appears here once the map is read.</p>
        )}
      </Table>
    );

  return (
    <div
      role="group"
      aria-label="3D view of the map. Drag to turn, scroll to zoom."
      className="relative flex min-h-64 flex-1 flex-col overflow-hidden rounded-lg border"
    >
      <div className="absolute inset-0">{body}</div>
    </div>
  );
}
