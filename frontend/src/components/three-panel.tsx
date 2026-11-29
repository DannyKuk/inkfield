"use client";

import dynamic from "next/dynamic";
import { Component, useEffect, useState, type ReactNode } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { createApi, type RunEvent, type Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { currentScene } from "@/lib/map-2d";
import { deriveTimeline } from "@/lib/run-stages";

// three.js needs the browser (WebGL, window), so the viewer is never rendered on the server.
const ThreeViewer = dynamic(() => import("@/components/three-viewer"), {
  ssr: false,
  loading: () => <Message>Loading 3D view…</Message>,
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
      return <Message role="alert">3D view unavailable. Your browser may not support WebGL.</Message>;
    }
    return this.props.children;
  }
}

function Message({ children, role }: { children: ReactNode; role?: "alert" }) {
  return (
    <div role={role} className="relative flex h-full items-center justify-center p-6 text-center text-sm text-muted-foreground">
      {children}
    </div>
  );
}

type SceneFetch = { runId: string; scene: Scene | null; layout: Layout | null } | { runId: string; failed: true } | null;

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
        ([scene, run]) => !stale && setResult({ runId, scene: currentScene(scene, run.versions ?? []), layout: run.layout ?? null }),
        () => !stale && setResult({ runId, failed: true }),
      );
    return () => {
      stale = true;
    };
  }, [runId, ready, attempt]);

  const mine = ready && result?.runId === runId ? result : null;
  return {
    scene: mine && "scene" in mine ? mine.scene : undefined,
    layout: mine && "layout" in mine ? mine.layout : null,
    failed: !!mine && "failed" in mine,
    retry: () => {
      setResult(null);
      setAttempt((n) => n + 1);
    },
  };
}

/** The 3D map of a run: what to show before, while and after the scene stage, then the viewer. */
export function ThreePanel({ runId, events }: { runId: string; events: readonly RunEvent[] }) {
  const timeline = deriveTimeline(events);
  const stage = timeline.stages.find((s) => s.key === "scene")?.status;
  const { scene, layout, failed, retry } = useScene(runId, stage === "done");

  let body: ReactNode;
  if (stage === "failed") {
    body = (
      <div className="p-4">
        <Alert variant="destructive">
          <AlertTitle>{"The 3D scene couldn't be built"}</AlertTitle>
          {timeline.error?.stage === "scene" && <AlertDescription>{timeline.error.message}</AlertDescription>}
        </Alert>
      </div>
    );
  } else if (stage === "running") {
    body = (
      <>
        <Skeleton className="absolute inset-0 rounded-none" />
        <Message>Building the 3D scene…</Message>
      </>
    );
  } else if (stage !== "done") {
    body = <Message>The 3D map appears when the scene is built.</Message>;
  } else if (failed) {
    body = (
      <div className="p-4">
        <Alert variant="destructive">
          <AlertTitle>{"The model didn't load"}</AlertTitle>
          <AlertDescription>
            <Button size="sm" variant="outline" onClick={retry}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  } else if (scene === undefined) {
    body = (
      <>
        <Skeleton className="absolute inset-0 rounded-none" />
        <Message>Loading model…</Message>
      </>
    );
  } else if (scene === null) {
    body = <Message>The 3D map is for an earlier version of the map.</Message>;
  } else {
    body = (
      <SceneErrorBoundary>
        <ThreeViewer runId={runId} scene={scene} layout={layout} />
      </SceneErrorBoundary>
    );
  }

  return (
    <div className="flex flex-1 flex-col gap-2">
      {scene?.note && <p className="text-sm text-muted-foreground">{scene.note}</p>}
      <div
        role="group"
        aria-label="3D view of the map. Drag to turn, scroll to zoom."
        className="relative min-h-64 flex-1 overflow-hidden rounded-lg border"
      >
        <div className="absolute inset-0">{body}</div>
      </div>
    </div>
  );
}
