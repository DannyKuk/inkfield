"use client";

import { Eraser, Image as ImageIcon, Keyboard, LoaderCircle, Minus, MousePointer2, Plus, Redo2, Square, Undo2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { EditorCanvas } from "@/components/editor-canvas";
import { EditorRules } from "@/components/editor-rules";
import { ShortcutsDialog } from "@/components/shortcuts-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Toggle } from "@/components/ui/toggle";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { canRedo, canUndo, deleteSelected, draftFrom, escape, initEditor, redo, setHeight, setTool, toLayout, undo } from "@/lib/editor";
import type { Draft, EditorState, Height, Point, Tool } from "@/lib/editor";
import { sameDraft, sizeText } from "@/lib/editor/draft";
import { GRID } from "@/lib/editor/geometry";
import { HEIGHT_KEYS, TOOL_KEYS, isTyping, keyAction, keysBelongToEditor, modifierName } from "@/lib/editor/keys";
import { saveProblem } from "@/lib/editor/save-problem";
import {
  MAX_ZOOM,
  MIN_ZOOM,
  ZOOM_STEP,
  cursorText,
  initialViewport,
  windowOf,
  zoomAt,
  zoomText,
} from "@/lib/editor/view";
import type { Viewport } from "@/lib/editor/view";
import { createApi } from "@/lib/api";
import type { LayoutCheck, LeftOutInk } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { useLiveCheck } from "@/lib/use-live-check";
import { usePhoto } from "@/lib/use-photo";
import { cn } from "@/lib/utils";

const DEFAULT_PHOTO_OPACITY = 40; // percent

type Icon = React.ComponentType<{ "aria-hidden"?: boolean }>;

const WallIcon: Icon = (props) => (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" {...props}>
    <path d="M3 3v10h10" />
  </svg>
);
const CoverIcon: Icon = (props) => <Square fill="currentColor" {...props} />;

const TOOLS: { tool: Tool; label: string; name: string; hint: string; icon?: Icon }[] = [
  { tool: "select", label: "Select", name: "Select", hint: "Move or resize a wall end, a cover or a marker", icon: MousePointer2 },
  { tool: "wall", label: "Wall", name: "Wall", hint: "Click to start, click again for each wall. Click the last point twice to stop", icon: WallIcon },
  { tool: "cover", label: "Cover", name: "Cover", hint: "Click its corners, then click the first corner to close it", icon: CoverIcon },
  { tool: "A", label: "A", name: "Spawn A", hint: "Place or move spawn A" },
  { tool: "B", label: "B", name: "Spawn B", hint: "Place or move spawn B" },
  { tool: "X", label: "X", name: "Objective X", hint: "Place or move the objective X" },
  { tool: "erase", label: "Erase", name: "Erase", hint: "Click a wall, a cover or a marker to remove it", icon: Eraser },
];

// The markers wear their map colours; chosen, they get a ring instead of the ink fill.
const MARKER =
  "size-8 rounded-full border-0 px-0 font-bold text-on-mark hover:text-on-mark hover:aria-pressed:text-on-mark aria-pressed:ring-2 aria-pressed:ring-foreground aria-pressed:ring-offset-2 aria-pressed:ring-offset-card";
const MARKER_STYLE: Partial<Record<Tool, string>> = {
  A: cn(MARKER, "bg-sky-700 hover:not-aria-pressed:bg-sky-700 aria-pressed:bg-sky-700 dark:bg-sky-500 dark:hover:not-aria-pressed:bg-sky-500 dark:aria-pressed:bg-sky-500"),
  B: cn(MARKER, "bg-orange-700 hover:not-aria-pressed:bg-orange-700 aria-pressed:bg-orange-700 dark:bg-orange-500 dark:hover:not-aria-pressed:bg-orange-500 dark:aria-pressed:bg-orange-500"),
  X: cn(MARKER, "bg-emerald-700 hover:not-aria-pressed:bg-emerald-700 aria-pressed:bg-emerald-700 dark:bg-emerald-500 dark:hover:not-aria-pressed:bg-emerald-500 dark:aria-pressed:bg-emerald-500"),
};

const SHAPE_TOOLS = TOOLS.slice(0, 3);
const PLACE_TOOLS = TOOLS.slice(3);

const noSubscription = () => () => {};

const SHEET = "border border-foreground bg-card text-card-foreground";
const Divider = () => <span aria-hidden className="mx-1 h-6 w-px self-center bg-border" />;
// The chip is left out of the button's name, so names stay "Wall", "Save" and so on.
const Chip = ({ children }: { children: ReactNode }) => (
  <kbd aria-hidden className="rounded-xs border border-current px-1 py-px font-mono text-[10px] leading-none opacity-75">
    {children}
  </kbd>
);

const HEIGHTS: { height: Height; label: string; hint: string }[] = [
  { height: "full", label: "Full", hint: "a wall, or a cover that blocks sight" },
  { height: "low", label: "Low", hint: "a fence line, or a cover players see over" },
];

// The chosen height wears the accent, so it reads as part of the Wall or Cover tool and not as an Erase option.
const HEIGHT_STYLE =
  "gap-1.5 px-2 text-[12.5px] aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground hover:aria-pressed:text-primary-foreground";

function ToolGroup({
  label,
  tools,
  tool,
  onTool,
}: {
  label: string;
  tools: typeof TOOLS;
  tool: Tool;
  onTool: (tool: Tool) => void;
}) {
  return (
    <ToggleGroup
      aria-label={label}
      variant="outline"
      spacing={1}
      className="max-w-full flex-wrap"
      value={tools.some((t) => t.tool === tool) ? [tool] : []}
      onValueChange={(value) => {
        const next = value[0] as Tool | undefined;
        if (next) onTool(next);
      }}
    >
      {tools.map(({ tool: id, label: text, name, hint, icon: Icon }) => (
        <Tooltip key={id}>
          <TooltipTrigger render={<ToggleGroupItem value={id} aria-label={name} className={MARKER_STYLE[id]} />}>
            {Icon && <Icon aria-hidden />}
            {text}
            {Icon && <Chip>{TOOL_KEYS[id]}</Chip>}
          </TooltipTrigger>
          <TooltipContent>
            {name} ({TOOL_KEYS[id]}): {hint}
          </TooltipContent>
        </Tooltip>
      ))}
    </ToggleGroup>
  );
}

const HEIGHT_NOTE: Record<"wall" | "cover", Record<Height, string>> = {
  wall: { full: "full wall", low: "low wall = fence" },
  cover: { full: "tall cover", low: "low cover" },
};

/** The editor: tools, canvas with pan and zoom, rule results, status line and saving. */
export function MapEditor({
  layout,
  onCancel,
  onSave,
  saveLabel = "Save and re-check",
  restart,
  lockReason,
  baseUrl,
  check,
  photoUrl,
  leftOut,
  statusNote,
  preview,
  fill,
  untouchedHint,
  cancelRef,
  onSavingChange,
}: {
  /** A blank map has no markers yet, so it is a draft; Save stays off until A, B and X are placed. */
  layout: Draft;
  /** Called when a save starts and when it ends, for buttons elsewhere that must wait. */
  onSavingChange?: (saving: boolean) => void;
  /** Filled with the Cancel action (asks first when there are edits), for a button elsewhere on the page. */
  cancelRef?: { current: (() => void) | null };
  /** Shown until the first edit, for a map that starts with something drawn. */
  untouchedHint?: string;
  /** The sheet picture to trace, as wide as the map; no controls show when it does not load. */
  photoUrl?: string;
  /** Ink the reader left off the map (pen dots, a note under it), shown greyed on the canvas. */
  leftOut?: readonly LeftOutInk[];
  baseUrl?: string;
  /** Rule check of a layout; defaults to the server's. Keep it the same function between renders. */
  check?: (layout: Layout, signal: AbortSignal) => Promise<LayoutCheck>;
  /** Called once the user has left the editor, after confirming if there were edits. */
  onCancel: () => void;
  /** Saves the map; a rejection keeps the editor open with the edits, and its reason is shown. */
  onSave?: (layout: Layout) => Promise<void>;
  /** The Save button's words; "Saving…" shows while it works. */
  saveLabel?: string;
  /** The run failed or stalled: saving an unchanged map restarts it, so Save stays on. */
  restart?: boolean;
  /** Why saving is off for now (an approval or a question waits); the edits stay and the user can go on. */
  lockReason?: string | null;
  /** A short fact for the status line, such as the map version being edited. */
  statusNote?: string;
  /** The side panel under the rules, where the live 3D preview goes; a function gets the draft as it is now. */
  preview?: ReactNode | ((draft: Draft) => ReactNode);
  /** The editor sits in a page that has a set height: the map scales to the space left, and Save stays in view. */
  fill?: boolean;
}) {
  const [start] = useState(() => draftFrom(layout));
  const [state, setState] = useState<EditorState>(() => initEditor(start));
  const [viewport, setViewport] = useState<Viewport>(() => initialViewport(start.size_m));
  const [cursor, setCursor] = useState<Point | null>(null);
  const rootRef = useRef<HTMLElement>(null);
  const [asking, setAsking] = useState(false);
  const [helping, setHelping] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [photoOn, setPhotoOn] = useState(true);
  const [photoOpacity, setPhotoOpacity] = useState(DEFAULT_PHOTO_OPACITY);
  const hasPhoto = usePhoto(photoUrl) === "ready";

  const draft = state.layout;
  const checkLayout = useMemo(() => check ?? createApi({ baseUrl }).checkLayout, [check, baseUrl]);
  const live = useLiveCheck(draft, checkLayout);
  const dirty = !sameDraft(draft, start);
  const size = draft.size_m;
  const shown = windowOf(size, viewport);
  const aspect = shown.w / shown.h;
  const empty = draft.walls.length === 0 && draft.covers.length === 0;

  function zoomTo(zoom: number) {
    const box = windowOf(size, viewport);
    setViewport(zoomAt(size, viewport, zoom, [box.x + box.w / 2, box.y + box.h / 2]));
  }

  function cancel() {
    if (saving) return;
    if (dirty) setAsking(true);
    else onCancel();
  }

  useEffect(() => {
    if (cancelRef) cancelRef.current = cancel;
  });
  useEffect(() => onSavingChange?.(saving), [saving, onSavingChange]);

  const whole = toLayout(draft);
  const saveNote = lockReason ?? (whole ? null : "Place A, B and X first.");
  const canSave = !!onSave && !!whole && (dirty || !!restart) && !saving && !lockReason;

  async function save() {
    if (!onSave || !whole || !canSave) return;
    setSaving(true);
    setProblem(null);
    try {
      await onSave(whole);
    } catch (error) {
      setProblem(saveProblem(error));
    } finally {
      setSaving(false);
    }
  }

  // The server cannot tell the platform, so the first client render agrees with it and the real name follows.
  const mod = useSyncExternalStore(noSubscription, modifierName, () => "Ctrl");
  const heightTool = state.tool === "wall" || state.tool === "cover" ? state.tool : null;
  const undoable = canUndo(state) && !state.drag;
  const redoable = canRedo(state) && !state.drag;

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const action = keyAction(event);
      if (!action) return;
      if (action === "save") event.preventDefault(); // never the browser's own save dialog
      if (isTyping(event.target) || asking || helping || saving) return;
      if (!keysBelongToEditor(event.target, rootRef.current)) return;
      if (action === "save") {
        if (!event.repeat) void save();
        return;
      }
      event.preventDefault();
      if (action === "help") setHelping(true);
      else if (action === "undo") setState(undo(state));
      else if (action === "redo") setState(redo(state));
      else if (action === "delete") setState(deleteSelected(state).state);
      else if (action === "escape") setState(escape(state));
      else if (state.drag) return;
      else if ("height" in action) setState(setHeight(state, action.height));
      else setState(setTool(state, action.tool));
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // `save` reads the latest state through the values below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state, saving, dirty, asking, helping, onSave, restart, lockReason]);

  return (
    <section
      ref={rootRef}
      aria-label="Map editor"
      className={cn("@container flex flex-col gap-3", fill && "wide:min-h-0 wide:flex-1")}
    >
      <TooltipProvider>
        <div
          inert={saving}
          role="toolbar"
          aria-label="Editor tools"
          className={cn(SHEET, "flex flex-wrap items-center gap-x-3 gap-y-2 px-2.5 py-2 shadow-sheet-sm")}
        >
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <ToolGroup label="Tools" tools={SHAPE_TOOLS} tool={state.tool} onTool={(t) => setState(setTool(state, t))} />
              <ToggleGroup
                aria-label="Height"
                variant="outline"
                spacing={0}
                disabled={heightTool === null}
                value={heightTool ? [state.heights[heightTool]] : []}
                onValueChange={(value) => {
                  const height = value[0] as Height | undefined;
                  if (height) setState(setHeight(state, height));
                }}
              >
                {HEIGHTS.map(({ height, label, hint }) => (
                  <Tooltip key={height}>
                    <TooltipTrigger
                      render={<ToggleGroupItem value={height} aria-label={label} className={HEIGHT_STYLE} />}
                    >
                      {label}
                      <Chip>{HEIGHT_KEYS[height]}</Chip>
                    </TooltipTrigger>
                    <TooltipContent>
                      {label} ({HEIGHT_KEYS[height]}): {hint}
                    </TooltipContent>
                  </Tooltip>
                ))}
              </ToggleGroup>
              {heightTool && (
                <span className="font-mono text-xs text-muted-foreground">{HEIGHT_NOTE[heightTool][state.heights[heightTool]]}</span>
              )}
            </div>
            <Divider />
            <ToolGroup label="Markers and erase" tools={PLACE_TOOLS} tool={state.tool} onTool={(t) => setState(setTool(state, t))} />
          </div>
          <Divider />
          <div className="flex items-center gap-1" role="group" aria-label="History">
            <Tooltip>
              <TooltipTrigger
                render={<Button variant="outline" size="icon" aria-label="Undo" disabled={!undoable} onClick={() => setState(undo(state))} />}
              >
                <Undo2 />
              </TooltipTrigger>
              <TooltipContent>Undo ({mod} + Z)</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger
                render={<Button variant="outline" size="icon" aria-label="Redo" disabled={!redoable} onClick={() => setState(redo(state))} />}
              >
                <Redo2 />
              </TooltipTrigger>
              <TooltipContent>Redo ({mod} + Shift + Z)</TooltipContent>
            </Tooltip>
          </div>
          {hasPhoto && (
            <>
              <Divider />
              <div className="flex items-center gap-2" role="group" aria-label="Photo">
                <Toggle variant="outline" pressed={photoOn} onPressedChange={setPhotoOn} aria-label="Show the photo">
                  <ImageIcon aria-hidden />
                  Photo
                </Toggle>
                <input
                  type="range"
                  aria-label="Photo opacity"
                  min={5}
                  max={100}
                  step={5}
                  value={photoOpacity}
                  disabled={!photoOn}
                  onChange={(event) => setPhotoOpacity(Number(event.target.value))}
                  className="w-24 accent-primary"
                />
                <span className="w-9 font-mono text-xs text-muted-foreground tabular-nums">{photoOn ? `${photoOpacity}%` : ""}</span>
              </div>
            </>
          )}
          <Divider />
          <div className="flex items-center gap-1" role="group" aria-label="Zoom">
            <Button variant="outline" size="icon" aria-label="Zoom out" disabled={viewport.zoom <= MIN_ZOOM} onClick={() => zoomTo(viewport.zoom / ZOOM_STEP)}>
              <Minus />
            </Button>
            <Button variant="outline" aria-label="Zoom to fit the whole map" className="min-w-16 font-mono text-xs tabular-nums" onClick={() => setViewport(initialViewport(size))}>
              {zoomText(viewport.zoom)}
            </Button>
            <Button variant="outline" size="icon" aria-label="Zoom in" disabled={viewport.zoom >= MAX_ZOOM} onClick={() => zoomTo(viewport.zoom * ZOOM_STEP)}>
              <Plus />
            </Button>
            <Button variant="outline" aria-label="Keyboard shortcuts" onClick={() => setHelping(true)}>
              <Keyboard aria-hidden />
              <kbd className="font-mono text-xs">?</kbd>
            </Button>
          </div>
        </div>
      </TooltipProvider>

      {(empty || (!dirty && untouchedHint)) && (
        <p className="text-sm text-muted-foreground">
          Pick a tool and click on the map to start.{!empty && !dirty && untouchedHint ? ` ${untouchedHint}` : ""}
        </p>
      )}

      <div
        inert={saving}
        className={cn(
          "grid gap-3 @3xl:grid-cols-[minmax(0,1fr)_21rem]",
          fill ? "wide:min-h-[24rem] wide:flex-1 wide:grid-rows-[minmax(0,1fr)]" : "items-start",
        )}
      >
        <div className={cn(SHEET, "flex min-w-0 flex-col gap-2 p-2 shadow-sheet")}>
          {/* With `fill`, this box takes the height the layout leaves and the map scales to fit inside it. */}
          <div className={cn("min-h-0", fill && "wide:flex-1 wide:[container-type:size]")}>
            <div
              style={{ "--aspect": aspect } as React.CSSProperties}
              className={cn("mx-auto w-full", fill && "wide:w-[min(100cqw,calc((100cqh-2px)*var(--aspect)))]")}
            >
              <EditorCanvas
                state={state}
                onState={setState}
                viewport={viewport}
                onViewport={setViewport}
                onCursor={setCursor}
                photo={hasPhoto && photoOn && photoUrl ? { url: photoUrl, opacity: photoOpacity / 100 } : undefined}
                leftOut={leftOut}
              />
            </div>
          </div>

          <p className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted-foreground tabular-nums" data-testid="editor-status">
            <span aria-label="Cursor">{cursorText(cursor)}</span>
            <span>snap {GRID} m</span>
            <span>Map {sizeText(draft)}</span>
            {statusNote && <span>{statusNote}</span>}
            {viewport.zoom > 1 && <span>Scroll to zoom, hold Space and drag to move</span>}
          </p>
        </div>
        {/* When the space is short the column scrolls as a whole; it takes focus so the keys can scroll it. */}
        <div
          {...(fill ? { tabIndex: 0, role: "region", "aria-label": "Rules and preview" } : {})}
          className={cn("flex min-w-0 flex-col gap-3 *:shrink-0", fill && "wide:min-h-0 wide:overflow-y-auto")}
        >
          <EditorRules live={live} onRetry={live.retry} botsAfter={saveLabel} />
          {typeof preview === "function" ? preview(draft) : preview}
        </div>
      </div>

      {problem && (
        <Alert variant="destructive">
          <AlertTitle>The map was not saved</AlertTitle>
          <AlertDescription>{problem}</AlertDescription>
        </Alert>
      )}

      <div className={cn(SHEET, "flex flex-wrap items-center justify-between gap-2 px-2.5 py-2 shadow-sheet-sm")}>
        <Button variant="outline" disabled={saving} onClick={cancel}>
          Cancel
        </Button>
        {onSave && (
          <div className="flex items-center gap-3">
            {saveNote && (
              <span id="save-locked" className="text-sm text-muted-foreground">
                {saveNote}
              </span>
            )}
            <Button disabled={!canSave} aria-describedby={saveNote ? "save-locked" : undefined} onClick={() => void save()}>
              {saving && <LoaderCircle className="animate-spin" aria-hidden />}
              {saving ? "Saving…" : saveLabel}
              {!saving && <Chip>{mod === "Cmd" ? "⌘S" : "Ctrl S"}</Chip>}
            </Button>
          </div>
        )}
      </div>

      <ShortcutsDialog open={helping} onOpenChange={setHelping} />

      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent showCloseButton={false} className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Discard your changes?</DialogTitle>
            <DialogDescription>The map goes back to how it was before you started editing.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAsking(false)}>
              Keep editing
            </Button>
            <Button variant="destructive" onClick={onCancel}>
              Discard
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
