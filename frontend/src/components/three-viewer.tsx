"use client";

import { useEffect, useRef, useState } from "react";
import type { Mesh, Object3D } from "three";
import ThreeScene, { type ViewMode } from "@/components/three-scene";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { createApi, type Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { loadModel } from "@/lib/load-model";
import { themeLabel } from "@/lib/scene-view";

const DEFAULT_SKY = "#d4d8dd";
const WALK_HINT = "Walk: click to start. WASD to move, mouse to look, Esc to stop.";

function dispose(model: Object3D) {
  model.traverse((node) => {
    const mesh = node as Mesh;
    if (!mesh.isMesh) return;
    mesh.geometry.dispose();
    for (const material of [mesh.material].flat()) material.dispose();
  });
}

/** The toolbar, the loaded `.glb` of the chosen theme and the messages around it. */
export default function ThreeViewer({ runId, scene, layout = null }: { runId: string; scene: Scene; layout?: Layout | null }) {
  const [theme, setTheme] = useState(scene.theme);
  const [mode, setMode] = useState<ViewMode>("orbit");
  const [locked, setLocked] = useState(false);
  const [loaded, setLoaded] = useState<Record<string, Object3D>>({});
  const [progress, setProgress] = useState<number | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [saveError, setSaveError] = useState<string | null>(null);
  const cache = useRef<Record<string, Object3D>>({});
  const lockRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (cache.current[theme]) return;
    let stale = false; // a result that comes after leaving this theme is not shown
    const { done, cancel } = loadModel(createApi().sceneFileUrl(runId, theme, "glb"), (fraction) => {
      if (!stale) setProgress(fraction);
    });
    done.then(
      (model) => {
        if (stale) return;
        cache.current[theme] = model;
        setLoaded({ ...cache.current });
        setFailed((was) => (was === theme ? null : was));
        setProgress(null);
      },
      () => {
        if (stale) return;
        setFailed(theme);
        setProgress(null);
      },
    );
    return () => {
      stale = true;
      cancel();
    };
  }, [runId, theme, attempt]);

  useEffect(() => {
    const models = cache.current;
    return () => Object.values(models).forEach(dispose);
  }, []);

  // While another theme downloads, the model already on screen stays.
  const shownTheme = loaded[theme] ? theme : Object.keys(loaded)[0];
  const model = shownTheme ? loaded[shownTheme] : null;
  const loading = !loaded[theme] && failed !== theme;

  function chooseTheme(next: string) {
    setSaveError(null);
    setFailed(null); // coming back to a theme that failed tries it again
    setProgress(null);
    setTheme(next);
  }

  function save(blob: Blob, name: string) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000); // some browsers drop the download if revoked at once
  }

  function downloadLayout() {
    if (layout) save(new Blob([JSON.stringify(layout, null, 2)], { type: "application/json" }), `${runId}-layout.json`);
  }

  // The API is on another origin, where a plain link can't set the file name.
  async function downloadGlb() {
    setSaveError(null);
    try {
      const response = await fetch(createApi().sceneFileUrl(runId, theme, "glb"));
      if (!response.ok) throw new Error(String(response.status));
      save(await response.blob(), `${runId}-${theme}.glb`);
    } catch {
      setSaveError("The .glb couldn't be downloaded. Try again.");
    }
  }

  function chooseMode(next: ViewMode) {
    if (document.pointerLockElement) document.exitPointerLock();
    setLocked(false);
    setMode(next);
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b p-2">
        <ToggleGroup
          variant="outline"
          aria-label="Camera"
          value={[mode]}
          onValueChange={(value) => value[0] && chooseMode(value[0] as ViewMode)}
        >
          <ToggleGroupItem value="orbit">Orbit</ToggleGroupItem>
          <ToggleGroupItem value="walk">Walk</ToggleGroupItem>
        </ToggleGroup>
        {scene.themes.length > 1 && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            Theme
            <ToggleGroup
              variant="outline"
              aria-label="Theme"
              value={[theme]}
              onValueChange={(value) => value[0] && chooseTheme(value[0])}
            >
              {scene.themes.map((t) => (
                <ToggleGroupItem key={t.name} value={t.name}>
                  {themeLabel(t.name)}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
          </div>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Button size="sm" variant="outline" disabled={!loaded[theme]} onClick={downloadGlb}>
            Download .glb
          </Button>
          <Button size="sm" variant="outline" disabled={!layout} onClick={downloadLayout}>
            Download layout JSON
          </Button>
        </div>
        {saveError && (
          <p role="alert" className="w-full text-sm text-destructive">
            {saveError}
          </p>
        )}
      </div>

      <div className="relative min-h-64 flex-1 overflow-hidden bg-muted">
        {/* Absolute box: the Canvas needs a parent with a definite size. */}
        {model && (
          <div className="absolute inset-0">
            <ThreeScene
              model={model}
              sky={scene.themes.find((t) => t.name === shownTheme)?.sky ?? DEFAULT_SKY}
              mode={mode}
              onLockChange={setLocked}
              lockRef={lockRef}
            />
          </div>
        )}

        {model && mode === "orbit" && (
          <p className="pointer-events-none absolute bottom-2 left-3 rounded-md bg-background/90 px-2 py-1 text-xs text-foreground shadow">
            Orbit: drag to turn, scroll to zoom.
          </p>
        )}
        {model && mode === "walk" && !locked && (
          <button
            type="button"
            onClick={() => lockRef.current?.()}
            className="absolute inset-0 flex items-end justify-center bg-black/20 p-4 text-center"
          >
            <span className="rounded-md bg-background/90 px-3 py-2 text-sm shadow">{WALK_HINT}</span>
          </button>
        )}
        {model && mode === "walk" && locked && (
          <p className="pointer-events-none absolute bottom-2 left-3 rounded-md bg-background/90 px-2 py-1 text-xs text-foreground shadow">
            WASD to move, mouse to look, Esc to stop.
          </p>
        )}

        {loading && (
          <div className="absolute inset-x-4 top-4 z-10 rounded-md border bg-background/90 p-3 shadow">
            <Progress value={progress === null ? null : Math.round(progress * 100)}>
              <span className="text-sm">Loading model…</span>
            </Progress>
          </div>
        )}
        {failed === theme && !loaded[theme] && (
          <div className="absolute inset-x-4 top-4 z-10">
            <Alert variant="destructive">
              <AlertTitle>The model {"didn't"} load</AlertTitle>
              <AlertDescription>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setFailed(null);
                    setAttempt((n) => n + 1);
                  }}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          </div>
        )}
      </div>
    </div>
  );
}
