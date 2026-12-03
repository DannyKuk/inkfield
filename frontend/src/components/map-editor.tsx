"use client";

import { LoaderCircle, Minus, Plus, Redo2, Undo2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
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
import type { LayoutCheck } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { useLiveCheck } from "@/lib/use-live-check";
import { usePhoto } from "@/lib/use-photo";

const DEFAULT_PHOTO_OPACITY = 40; // percent

const TOOLS: { tool: Tool; label: string; name: string; hint: string }[] = [
  { tool: "select", label: "Select", name: "Select", hint: "Move or resize a wall end, a cover or a marker" },
  { tool: "wall", label: "Wall", name: "Wall", hint: "Click to start, click again for each wall. Click the last point twice to stop" },
  { tool: "cover", label: "Cover", name: "Cover", hint: "Click its corners, then click the first corner to close it" },
  { tool: "A", label: "A", name: "Spawn A", hint: "Place or move spawn A" },
  { tool: "B", label: "B", name: "Spawn B", hint: "Place or move spawn B" },
  { tool: "X", label: "X", name: "Objective X", hint: "Place or move the objective X" },
  { tool: "erase", label: "Erase", name: "Erase", hint: "Click a wall, a cover or a marker to remove it" },
];

const HEIGHTS: { height: Height; label: string; hint: string }[] = [
  { height: "full", label: "Full", hint: "a wall, or a cover that blocks sight" },
  { height: "low", label: "Low", hint: "a fence line, or a cover players see over" },
];

/** The editor in place of the 2D map: tools, canvas with pan and zoom, rule results, status line and saving. */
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

  const mod = modifierName();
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
    <section ref={rootRef} aria-label="Map editor" className="@container flex flex-col gap-3">
      <TooltipProvider>
        <div inert={saving} className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <ToggleGroup
              aria-label="Tools"
              variant="outline"
              spacing={1}
              value={[state.tool]}
              onValueChange={(value) => {
                const tool = value[0] as Tool | undefined;
                if (tool) setState(setTool(state, tool));
              }}
            >
              {TOOLS.map(({ tool, label, name, hint }) => (
                <Tooltip key={tool}>
                  <TooltipTrigger render={<ToggleGroupItem value={tool} aria-label={name} />}>{label}</TooltipTrigger>
                  <TooltipContent>
                    {name} ({TOOL_KEYS[tool]}): {hint}
                  </TooltipContent>
                </Tooltip>
              ))}
            </ToggleGroup>
            <ToggleGroup
              aria-label="Height"
              variant="outline"
              spacing={1}
              disabled={heightTool === null}
              value={heightTool ? [state.heights[heightTool]] : []}
              onValueChange={(value) => {
                const height = value[0] as Height | undefined;
                if (height) setState(setHeight(state, height));
              }}
            >
              {HEIGHTS.map(({ height, label, hint }) => (
                <Tooltip key={height}>
                  <TooltipTrigger render={<ToggleGroupItem value={height} aria-label={label} />}>{label}</TooltipTrigger>
                  <TooltipContent>
                    {label} ({HEIGHT_KEYS[height]}): {hint}
                  </TooltipContent>
                </Tooltip>
              ))}
            </ToggleGroup>
          </div>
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
            <div className="flex items-center gap-2" role="group" aria-label="Photo">
              <Toggle variant="outline" pressed={photoOn} onPressedChange={setPhotoOn} aria-label="Show the photo">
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
                className="w-24 accent-foreground"
              />
              <span className="w-9 text-xs text-muted-foreground tabular-nums">{photoOn ? `${photoOpacity}%` : ""}</span>
            </div>
          )}
          <div className="flex items-center gap-1" role="group" aria-label="Zoom">
            <Button variant="outline" size="icon" aria-label="Zoom out" disabled={viewport.zoom <= MIN_ZOOM} onClick={() => zoomTo(viewport.zoom / ZOOM_STEP)}>
              <Minus />
            </Button>
            <Button variant="outline" aria-label="Zoom to fit the whole map" className="min-w-16 tabular-nums" onClick={() => setViewport(initialViewport(size))}>
              {zoomText(viewport.zoom)}
            </Button>
            <Button variant="outline" size="icon" aria-label="Zoom in" disabled={viewport.zoom >= MAX_ZOOM} onClick={() => zoomTo(viewport.zoom * ZOOM_STEP)}>
              <Plus />
            </Button>
          </div>
        </div>
      </TooltipProvider>

      {(empty || (!dirty && untouchedHint)) && (
        <p className="text-sm text-muted-foreground">
          Pick a tool and click on the map to start.{!empty && !dirty && untouchedHint ? ` ${untouchedHint}` : ""}
        </p>
      )}

      <div inert={saving} className="grid gap-3 @3xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-3">
          <EditorCanvas
            state={state}
            onState={setState}
            viewport={viewport}
            onViewport={setViewport}
            onCursor={setCursor}
            photo={hasPhoto && photoOn && photoUrl ? { url: photoUrl, opacity: photoOpacity / 100 } : undefined}
          />

          <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground tabular-nums" data-testid="editor-status">
            <span aria-label="Cursor">{cursorText(cursor)}</span>
            <span>snap {GRID} m</span>
            <span>Map {sizeText(draft)}</span>
            {viewport.zoom > 1 && <span>Scroll to zoom, hold Space and drag to move</span>}
          </p>
        </div>
        <EditorRules live={live} onRetry={live.retry} />
      </div>

      {problem && (
        <Alert variant="destructive">
          <AlertTitle>The map was not saved</AlertTitle>
          <AlertDescription>{problem}</AlertDescription>
        </Alert>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="outline" disabled={saving} onClick={cancel}>
          Cancel
        </Button>
        <Button variant="outline" onClick={() => setHelping(true)}>
          Keyboard shortcuts <kbd className="ml-1 rounded border px-1 text-xs">?</kbd>
        </Button>
        {onSave && (
          <div className="flex items-center gap-2">
            {saveNote && (
              <span id="save-locked" className="text-xs text-muted-foreground">
                {saveNote}
              </span>
            )}
            <Button disabled={!canSave} aria-describedby={saveNote ? "save-locked" : undefined} onClick={() => void save()}>
              {saving && <LoaderCircle className="animate-spin" aria-hidden />}
              {saving ? "Saving…" : saveLabel}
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
