"use client";

import { Download, Maximize, Minimize, Play, X } from "lucide-react";
import { useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Object3D } from "three";
import { SceneBots } from "@/components/scene-bots";
import ThreeScene, { type ViewMode } from "@/components/three-scene";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Toggle } from "@/components/ui/toggle";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { createApi, type KillZones, type Point, type RuleResult, type Scene } from "@/lib/api";
import { buildInkModel, buildKillZones, buildRemovedPieces, disposeModel } from "@/lib/ink-model";
import { DotLayer, NoteList } from "@/components/ink-notes";
import { SidesContext, sideBands, StripContext, useReportClearance } from "@/lib/model-clearance";
import { inkDots, inkNoteLines, type InkDot, type InkNoteLine } from "@/lib/ink-notes";
import { useWide } from "@/lib/use-wide";
import { useRuleLight } from "@/lib/rule-light";
import type { Layout } from "@/lib/layout";
import { loadModel } from "@/lib/load-model";
import { layoutProblem } from "@/lib/map-2d";
import { themeLabel } from "@/lib/scene-view";
import { buildSketchFloor, disposeSketchFloor } from "@/lib/sketch-floor";
import { useInkPalette } from "@/lib/use-ink-palette";
import { useSketchPref, useSketchTexture } from "@/lib/use-sketch-floor";
import { useWalkerReport } from "@/lib/walker";
import { cn } from "@/lib/utils";

export const INK = "ink";
// The scene stage builds these; their buttons show, switched off, until it has.
const COMING_THEMES = ["industrial", "desert"];
const DEFAULT_SKY = "#d4d8dd";
const WALK_HINT = "Walk: click to start. WASD to move, mouse to look, Esc to stop.";
const HINTS: Record<ViewMode, string> = {
  orbit: "Drag to orbit, scroll to zoom. Walk puts you at spawn A.",
  top: "Top view: drag to turn, scroll to zoom.",
  walk: "WASD to move, mouse to look, Esc to stop.",
};
const HINT_BAND_PX = 44; // the hint under the model and a gap
const CHIP ="rounded-sm border border-foreground bg-card text-foreground shadow-sheet-sm";
const SHEET = "border border-foreground bg-card text-card-foreground shadow-sheet";

/** Fullscreen for one element; `supported` is false where the browser has none (iPhone Safari). */
function useFullscreen(interrupt: unknown) {
  const ref = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  const [supported] = useState(() => typeof document !== "undefined" && !!document.fullscreenEnabled);
  useEffect(() => {
    // Esc leaves fullscreen without the button, so follow the browser.
    const follow = () => setFull(!!ref.current && document.fullscreenElement === ref.current);
    document.addEventListener("fullscreenchange", follow);
    return () => document.removeEventListener("fullscreenchange", follow);
  }, []);
  // Dialogs open outside the viewer, where fullscreen would hide them.
  useEffect(() => {
    if (ref.current && document.fullscreenElement === ref.current) document.exitFullscreen?.()?.catch(() => {});
  }, [interrupt]);
  const toggle = () => {
    const done = full ? document.exitFullscreen?.() : ref.current?.requestFullscreen?.();
    done?.catch(() => {}); // refused (not from a click, or blocked): the view just stays as it is
  };
  return { ref, full, supported, toggle };
}

/** The height of an element in pixels, followed as it changes (a toolbar that wraps); `fallback` until measured. */
function useHeight(fallback: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setHeight((was) => el.getBoundingClientRect().height || was); // 0 while hidden: keep the last height
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [fallback]);
  return { ref, height };
}

/** How far down the model's top the stage strip's steps card reaches; 0 when it is not over the model (stacked layout, fullscreen). */
function useStripBottom(rootRef: React.RefObject<HTMLElement | null>, full: boolean) {
  const strip = useContext(StripContext).el;
  const [bottom, setBottom] = useState(0);
  useEffect(() => {
    const root = rootRef.current;
    if (!strip || !root || full) {
      setBottom(0);
      return;
    }
    const measure = () => {
      const top = root.getBoundingClientRect();
      if (!top.width && !top.height) return; // hidden (the editor is open): its top is the window's, not the model's
      setBottom(Math.max(0, Math.ceil(strip.getBoundingClientRect().bottom - top.top)));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(strip);
    observer.observe(root);
    return () => observer.disconnect();
  }, [strip, full, rootRef]);
  // The tallest it has been while over the model: a stage's progress bar grows the card, and the map must not move with it.
  const [tallest, setTallest] = useState(0);
  if (bottom === 0 ? tallest !== 0 : bottom > tallest) setTallest(bottom);
  return tallest;
}

/** How far the floating sheets reach into the model from each side; none when they are not over it (stacked layout, fullscreen, the editor open). */
function useSideBands(rootRef: React.RefObject<HTMLElement | null>, active: boolean) {
  const { left, right } = useContext(SidesContext);
  const [bands, setBands] = useState({ left: 0, right: 0 });
  useEffect(() => {
    const root = rootRef.current;
    if (!active || !root || (!left && !right)) {
      setBands((was) => (was.left || was.right ? { left: 0, right: 0 } : was));
      return;
    }
    const boxes = (el: HTMLElement | null) => Array.from(el?.children ?? [], (child) => child.getBoundingClientRect());
    const measure = () => {
      const next = sideBands(root.getBoundingClientRect(), boxes(left), boxes(right));
      if (next) setBands((was) => (was.left === next.left && was.right === next.right ? was : next));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    for (const el of [root, left, right]) if (el) observer.observe(el);
    return () => observer.disconnect();
  }, [left, right, active, rootRef]);
  return bands;
}

/** The look switch, camera, kill zones and fullscreen over the model: ink from the layout, or a theme's `.glb`. */
export default function ThreeViewer({
  runId,
  scene = null,
  layout = null,
  barriers = null,
  killZones = null,
  removed = null,
  rules = null,
  pickedRule = null,
  onPickRule,
  notice = null,
  interrupt,
  watchVersion = null,
}: {
  runId: string;
  /** The themed scenes; null until the scene stage has built them for this layout. */
  scene?: Scene | null;
  /** The map the ink model is drawn from. */
  layout?: Layout | null;
  /** The map's open-edge lines from the rule check (of the same layout version), drawn as fences the walker stops at. */
  barriers?: [Point, Point][] | null;
  killZones?: KillZones | null;
  /** What a previewed fix card removes, drawn as red dashed outlines on the ink model. */
  removed?: { covers: readonly (readonly Point[])[]; walls: readonly { a: Point; b: Point }[] } | null;
  /** The rule results of the same layout version: each failed rule with a place gets a dot on the model (and a line on the notes list where the Rules list is not on screen). */
  rules?: RuleResult[] | null;
  /** The rule picked in the rules sheet, and what a click on a dot or line does (the sheet's own pick). */
  pickedRule?: number | null;
  onPickRule?: (id: number) => void;
  /** A sheet over the model (the scene is building, failed or out of date); the model stays usable under it. */
  notice?: ReactNode;
  /** Leaves fullscreen whenever it changes, so a question that opens can be seen. */
  interrupt?: unknown;
  /** The map version the bots' recorded rounds can be watched on, or null when there are none for the map on screen. */
  watchVersion?: number | null;
}) {
  const [look, setLook] = useState(INK);
  const [before, setBefore] = useState<string | null>(null); // stays on screen while the next look loads
  const [mode, setMode] = useState<ViewMode>("orbit");
  const [locked, setLocked] = useState(false);
  const [zonesShown, setZonesShown] = useState(true);
  const [showSketch, setShowSketch] = useSketchPref(runId);
  const [showNotes, setShowNotes] = useState(true);
  const [watching, setWatching] = useState(false);
  const [figures, setFigures] = useState<Object3D | null>(null);
  const [roundPlaying, setRoundPlaying] = useState(false);
  const [roundTick, setRoundTick] = useState(0);
  const redrawRound = useCallback(() => setRoundTick((n) => n + 1), []);
  // The zones' tint hides the bots and their shots: off while they play unless asked for, and the map's own choice is kept.
  const [zonesWatching, setZonesWatching] = useState(false);
  if (watching && watchVersion === null) setWatching(false);
  const showZones = watching ? zonesWatching : zonesShown;
  const setShowZones = watching ? setZonesWatching : setZonesShown;
  const { lit, setLit } = useRuleLight();
  const [loaded, setLoaded] = useState<Record<string, Object3D>>({});
  const [progress, setProgress] = useState<number | null>(null);
  const [failed, setFailed] = useState<string | null>(null); // the file (version and theme) that failed
  const [attempt, setAttempt] = useState(0);
  const [saveError, setSaveError] = useState<string | null>(null);
  const cache = useRef<Record<string, Object3D>>({});
  const lockRef = useRef<(() => void) | null>(null);
  const reportWalker = useWalkerReport();
  // The canvas may unmount before its rig can say that walking stopped.
  useEffect(() => () => reportWalker?.(null), [reportWalker]);
  const { ref: fullscreenRef, full, supported: canFullscreen, toggle: toggleFullscreen } = useFullscreen(interrupt);
  const palette = useInkPalette();
  const { ref: toolbarRef, height: toolbarPx } = useHeight(32);

  const drawable = !!layout && !layoutProblem(layout);
  const themes = scene?.themes ?? [];
  const looks = [...(drawable ? [INK] : []), ...themes.map((t) => t.name)];
  const shown = looks.includes(look) ? look : (looks[0] ?? null);
  const themed = shown !== null && shown !== INK;
  // A scene rebuilt for a newer layout has the same file names, so files are kept per layout version.
  const version = scene?.layout_version ?? null;
  const fileKey = (name: string) => `${version}/${name}`;

  const ink = useMemo(() => (layout && !layoutProblem(layout) ? buildInkModel(layout, palette, barriers ?? []) : null), [layout, palette, barriers]);
  useEffect(
    () => () => {
      if (ink) disposeModel(ink);
    },
    [ink],
  );

  const size = layout?.size_m;
  const zones = useMemo(
    () =>
      killZones
        ? buildKillZones(killZones, size ?? [killZones.cols * killZones.cell_m, killZones.rows * killZones.cell_m], palette.zone)
        : null,
    [killZones, size, palette.zone],
  );
  const gone = useMemo(() => (removed ? buildRemovedPieces(removed, palette.removed) : null), [removed, palette.removed]);
  useEffect(
    () => () => {
      if (gone) disposeModel(gone);
    },
    [gone],
  );
  useEffect(
    () => () => {
      if (zones) disposeModel(zones);
    },
    [zones],
  );

  useEffect(() => {
    const key = `${version}/${shown}`;
    if (!themed || cache.current[key]) return;
    let stale = false; // a result that comes after leaving this look is not shown
    const { done, cancel } = loadModel(createApi().sceneFileUrl(runId, shown, "glb"), (fraction) => {
      if (!stale) setProgress(fraction);
    });
    done.then(
      (model) => {
        if (stale) return;
        cache.current[key] = model;
        setLoaded({ ...cache.current });
        setFailed((was) => (was === key ? null : was));
        setProgress(null);
      },
      () => {
        if (stale) return;
        setFailed(key);
        setProgress(null);
      },
    );
    return () => {
      stale = true;
      cancel();
    };
  }, [runId, shown, themed, version, attempt]);

  useEffect(() => {
    for (const key of Object.keys(cache.current)) {
      if (key.startsWith(`${version}/`)) continue;
      disposeModel(cache.current[key]);
      delete cache.current[key];
    }
  }, [version]);

  useEffect(() => {
    const models = cache.current;
    return () => Object.values(models).forEach(disposeModel);
  }, []);

  // A run with no photo (a drawn map) has no texture, so no switch.
  const sketch = useSketchTexture(drawable ? createApi().sketchUrl(runId) : undefined);
  const sketchFloor = useMemo(() => (sketch && size ? buildSketchFloor(sketch, size) : null), [sketch, size]);
  useEffect(
    () => () => {
      if (sketchFloor) disposeSketchFloor(sketchFloor);
    },
    [sketchFloor],
  );

  const notes = useMemo<InkNoteLine[]>(() => (rules && size ? inkNoteLines(rules) : []), [rules, size]);
  const dots = useMemo<InkDot[]>(() => (rules && size ? inkDots(rules, size) : []), [rules, size]);
  const dotBoxes = useRef(new Map<string, HTMLElement>());
  // Not while walking: the camera is then in the map, and a dot would stand in the way.
  const shownDots = showNotes && mode !== "walk" ? dots : [];
  // Rules are gone for a moment (a card's After preview, a check pending after an edit): keep the last answer so the model stays put.
  const [hadDots, setHadDots] = useState(false);
  if (rules && size && hadDots !== dots.length > 0) setHadDots(dots.length > 0);
  // The notes list stands in for the Rules list where that is not on screen: fullscreen, and a window too narrow for the sheets to float.
  const wide = useWide();
  const listDocked = full || !wide;
  const shownNotes = listDocked && shownDots.length > 0 ? notes : [];
  const listMayShow = listDocked && showNotes && mode !== "walk" && (rules && size ? dots.length > 0 : hadDots);
  // The tallest the toolbar has been: it loses a row while a card preview hides Notes and Kill zones, and the model must not move.
  const [tallestToolbar, setTallestToolbar] = useState(toolbarPx);
  if (toolbarPx > tallestToolbar) setTallestToolbar(toolbarPx);
  const toolbarBand = Math.max(toolbarPx, tallestToolbar) + 16;
  // The map also stays out from under the stage strip, which floats over the top centre of the model.
  const stripBottom = useStripBottom(fullscreenRef, full);
  const frameTop = Math.max(toolbarBand, stripBottom + 8);
  // And out from under the Plan and Bots sheets, so the whole map sits in the free space between them.
  const sides = useSideBands(fullscreenRef, wide && !full);
  const frame = useMemo(() => ({ top: frameTop, bottom: HINT_BAND_PX, left: sides.left, right: sides.right }), [frameTop, sides]);
  // The floating sheets start below the toolbar; they sit beside the strip, so it does not count.
  useReportClearance(toolbarBand, toolbarBand);

  const modelOf = (name: string | null) => (name === INK ? ink : name ? (loaded[fileKey(name)] ?? null) : null);
  const onScreen = modelOf(shown) ? shown : modelOf(before) ? before : themes.find((t) => loaded[fileKey(t.name)])?.name ?? null;
  const model = modelOf(onScreen);
  const loading = themed && !loaded[fileKey(shown)] && failed !== fileKey(shown);
  const sky = onScreen === INK ? null : (themes.find((t) => t.name === onScreen)?.sky ?? DEFAULT_SKY);

  function chooseLook(next: string) {
    setSaveError(null);
    setFailed(null); // coming back to a look that failed tries it again
    setProgress(null);
    setBefore(onScreen);
    setLook(next);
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
    if (!themed) return;
    setSaveError(null);
    try {
      const response = await fetch(createApi().sceneFileUrl(runId, shown, "glb"));
      if (!response.ok) throw new Error(String(response.status));
      save(await response.blob(), `${runId}-${shown}.glb`);
    } catch {
      setSaveError("The .glb couldn't be downloaded. Try again.");
    }
  }

  function chooseMode(next: ViewMode) {
    if (document.pointerLockElement) document.exitPointerLock();
    setLocked(false);
    setMode(next);
  }

  const lookNames = [...(drawable ? [INK] : []), ...(scene ? themes.map((t) => t.name) : COMING_THEMES)];

  return (
    <div
      ref={fullscreenRef}
      data-look={onScreen ?? "none"}
      // Not through cn: tailwind-merge takes bg-graph for a colour and drops bg-background.
      className={`relative h-full min-h-64 overflow-hidden ${onScreen === INK || !model ? "bg-background bg-graph" : "bg-muted"}`}
    >
      {/* Absolute box: the Canvas needs a parent with a definite size. */}
      {model && (
        <div className="absolute inset-0">
          <ThreeScene
            model={model}
            overlay={onScreen === INK && gone ? gone : showZones ? zones : null}
            underlay={onScreen === INK && showSketch ? sketchFloor : null}
            dots={shownDots}
            dotBoxes={dotBoxes}
            frame={frame}
            notesShown={listMayShow}
            sky={sky}
            theme={onScreen === INK ? null : onScreen}
            figures={watching ? figures : null}
            live={watching && !!figures && roundPlaying}
            redraw={roundTick}
            mode={mode}
            onLockChange={setLocked}
            lockRef={lockRef}
            onWalk={reportWalker}
          />
        </div>
      )}

      {model && shownDots.length > 0 && (
        <DotLayer dots={shownDots} picked={pickedRule} lit={lit} onPick={onPickRule} onLight={setLit} boxes={dotBoxes} />
      )}
      {/* Docked top-left under the toolbar, in the column the camera keeps free; it stays put while orbiting. */}
      {model && shownNotes.length > 0 && (
        <div
          className="pointer-events-none absolute bottom-11 left-2 z-20 flex max-h-[40%] flex-col"
          style={{ top: toolbarPx + 16 }}
        >
          <NoteList lines={shownNotes} picked={pickedRule} lit={lit} onPick={onPickRule} onLight={setLit} />
        </div>
      )}

      {model && mode === "walk" && !locked && (
        <button
          type="button"
          onClick={() => lockRef.current?.()}
          className={cn("absolute inset-0 flex items-end justify-center bg-foreground/10 p-4 text-center", watching && "pb-32")}
        >
          <span className={cn(CHIP, "px-3 py-2 text-sm")}>{WALK_HINT}</span>
        </button>
      )}
      {model && !(mode === "walk" && !locked) && (
        <p className={cn(CHIP, "pointer-events-none absolute left-1/2 max-w-[calc(100%-1.5rem)] -translate-x-1/2 px-2 py-1 text-center text-xs", watching ? "bottom-32" : "bottom-3")}>
          {HINTS[mode]}
        </p>
      )}
      {/* Above the walk overlay, so the round can be paused or moved on before walking in. */}
      {model && watching && watchVersion !== null && (
        <div className="pointer-events-none absolute inset-x-3 bottom-3 z-20 flex justify-center">
          <SceneBots runId={runId} layoutVersion={watchVersion} onFigures={setFigures} onLive={setRoundPlaying} onRedraw={redrawRound} />
        </div>
      )}

      {/* The controls float over the model; only the controls themselves take clicks, so the boxes around them are none and their children auto. */}
      {/* Where the stage strip floats over the model (wide, not fullscreen), the groups keep to the sides of it and wrap there. */}
      <div
        ref={toolbarRef}
        data-testid="model-toolbar"
        className={cn(
          "pointer-events-none absolute inset-x-2 top-2 z-20 flex flex-wrap items-start gap-2",
          !full && "wide:grid wide:grid-cols-[minmax(0,1fr)_calc(var(--strip-w,0rem)+2rem)_minmax(0,1fr)]",
        )}
      >
        <div className="pointer-events-none contents wide:flex wide:flex-wrap wide:items-start wide:gap-2 [&>*]:pointer-events-auto">
        <ToggleGroup
          variant="outline"
          size="sm"
          spacing={0}
          aria-label="Camera"
          className="bg-card shadow-sheet-sm"
          value={[mode]}
          onValueChange={(value) => value[0] && chooseMode(value[0] as ViewMode)}
        >
          <ToggleGroupItem value="orbit">Orbit</ToggleGroupItem>
          <ToggleGroupItem value="walk">Walk</ToggleGroupItem>
          <ToggleGroupItem value="top">Top</ToggleGroupItem>
        </ToggleGroup>
        {lookNames.length > 1 && (
          <ToggleGroup
            variant="outline"
            size="sm"
            spacing={0}
            aria-label="Look"
            className="bg-card shadow-sheet-sm"
            value={shown ? [shown] : []}
            onValueChange={(value) => value[0] && chooseLook(value[0])}
          >
            {lookNames.map((name) => (
              <ToggleGroupItem
                key={name}
                value={name}
                disabled={name !== INK && !scene}
                title={name !== INK && !scene ? "Ready when the Scene stage has built it" : undefined}
              >
                {themeLabel(name)}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        )}
        {watchVersion !== null && (
          <Button size="sm" variant={watching ? "outline" : "default"} className="shadow-sheet-sm" onClick={() => {
              setZonesWatching(false);
              setWatching((was) => !was);
            }}>
            {watching ? <X data-icon="inline-start" /> : <Play data-icon="inline-start" />}
            {watching ? "Stop watching" : "Watch the bots play"}
          </Button>
        )}
        </div>
        <div className="pointer-events-none ml-auto flex flex-wrap items-center justify-end gap-2 wide:col-start-3 [&>*]:pointer-events-auto">
          {onScreen === INK && sketchFloor && (
            <Toggle
              variant="outline"
              size="sm"
              className="bg-card shadow-sheet-sm"
              pressed={showSketch}
              onPressedChange={setShowSketch}
            >
              Sketch
            </Toggle>
          )}
          {dots.length > 0 && (
            <Toggle
              variant="outline"
              size="sm"
              className="bg-card shadow-sheet-sm"
              pressed={showNotes}
              onPressedChange={setShowNotes}
            >
              Notes
            </Toggle>
          )}
          {zones && (
            <Toggle
              variant="outline"
              size="sm"
              className="bg-card shadow-sheet-sm"
              pressed={showZones}
              onPressedChange={setShowZones}
            >
              Kill zones
            </Toggle>
          )}
          {themed && (
            <Button size="sm" variant="outline" disabled={!loaded[fileKey(shown)]} onClick={downloadGlb}>
              <Download data-icon="inline-start" />
              Download .glb
            </Button>
          )}
          <Button size="sm" variant="outline" disabled={!layout} onClick={downloadLayout}>
            <Download data-icon="inline-start" />
            Download layout JSON
          </Button>
          {canFullscreen && (
            <Button size="sm" variant="outline" onClick={toggleFullscreen}>
              {full ? <Minimize data-icon="inline-start" /> : <Maximize data-icon="inline-start" />}
              {full ? "Exit fullscreen" : "Fullscreen"}
            </Button>
          )}
        </div>
        {saveError && (
          <p role="alert" className={cn(CHIP, "pointer-events-auto w-full px-2 py-1 text-sm text-destructive wide:col-span-3")}>
            {saveError}
          </p>
        )}
      </div>

      <div className="pointer-events-none absolute inset-x-0 top-14 z-10 flex flex-col wide:top-32 items-center gap-2 px-4 [&>*]:pointer-events-auto">
        {loading && (
          <div className={cn(SHEET, "w-full max-w-sm p-3")}>
            <Progress value={progress === null ? null : Math.round(progress * 100)}>
              <span className="text-sm font-medium">Loading the {themeLabel(shown)} model…</span>
            </Progress>
          </div>
        )}
        {themed && failed === fileKey(shown) && !loaded[fileKey(shown)] && (
          <Alert variant="destructive" className="w-full max-w-sm">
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
        )}
        {notice}
      </div>
    </div>
  );
}
